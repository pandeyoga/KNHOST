"""Empat pagar yang merah di cabang kerja: keputusan yang menimpa keputusan orang lain, PO yang membawa lini dan papan tahapnya, dan nominal minus."""
import json

import pytest
from pembantu_pp07 import barang, dunia, kontrak
from pembantu_pp41 import KSC, REK, uid
from test_GB_PP07_pintu_po import _lewat_form, _lewat_penawaran, _lewat_permintaan, _tanpa_batas_nilai  # noqa: F401
from test_GB_PP41_batal_uang import batal, d, maju, post  # noqa: F401

pytestmark = pytest.mark.anyio


# ═══ Dua orang bersamaan ══════════════════════════════════════════════════════════════════════════════════════════════
async def test_denda_dibebaskan_di_sela_batal_bayar(d, monkeypatch):  # noqa: F811
    """Sisanya dibebaskan rekannya sesudah pembatalannya memeriksa: putusan bebas itu tidak tertimpa."""
    from services import atomic_claim as saga
    did, butir, _ = await maju(d, "bayar_denda")
    asli, hasil = saga.claim, []

    async def klaim(coll, doc_id, aksi, **k):
        if coll == "penalties" and not hasil:
            hasil.append(None)
            hasil[0] = await post(d, f"/api/penalties/{did}/waive", {"reason_code": "penalty_waiver", "note": "langganan lama"})
        return await asli(coll, doc_id, aksi, **k)
    monkeypatch.setattr(saga, "claim", klaim)
    r = await batal(d, "bayar_denda", did, butir)
    p = await d["db"].penalties.find_one({"id": did})
    assert hasil[0].status_code == 200 and r.status_code == 409, (hasil[0].text, r.text)
    assert (p["status"], p["paid_amount"], p["amount"]) == ("waived", 60_000, 60_000) and "saga_lock" not in p
    assert (await d["db"].cash_transactions.find_one({"id": p["payments"][0]["cash_txn_id"]}))["status"] != "void"


async def test_denda_dilunasi_di_sela_batal_bayar(d, monkeypatch):  # noqa: F811
    """Sisanya baru dibayar, dan sebelum notanya ditandai lunas pembayaran pertamanya dibatalkan: notanya tetap terhutang."""
    from services import penalty_service as ps
    did, butir, _ = await maju(d, "bayar_denda")
    asli, hasil = ps.get, []

    async def baca(pid):
        p = await asli(pid)
        if p and p["id"] == did and not hasil and p["status"] == "issued" and p["paid_amount"] >= p["amount"]:
            hasil.append(None)
            hasil[0] = await batal(d, "bayar_denda", did, butir)
        return p
    monkeypatch.setattr(ps, "get", baca)
    r = await post(d, f"/api/penalties/{did}/pay", {"amount": 40_000, "account_id": REK})
    assert r.status_code == 200 and hasil and hasil[0].status_code == 200, (r.text, hasil and hasil[0].text)
    p = await d["db"].penalties.find_one({"id": did})
    assert (p["status"], p["paid_amount"]) == ("issued", 40_000), p["status"]


async def test_batal_bayar_nota_yang_sudah_lunas_membuka_notanya(d):  # noqa: F811
    did, butir, _ = await maju(d, "bayar_denda")
    assert (await post(d, f"/api/penalties/{did}/pay", {"amount": 40_000, "account_id": REK})).status_code == 200
    assert (await d["db"].penalties.find_one({"id": did}))["status"] == "paid"
    assert (await batal(d, "bayar_denda", did, butir)).status_code == 200
    p = await d["db"].penalties.find_one({"id": did})
    assert (p["status"], p["paid_amount"]) == ("issued", 40_000)


async def test_harga_khusus_diakhiri_di_sela_penggantinya_dibatalkan(db, monkeypatch):
    """Harga lama yang masih berjalan sampai penggantinya mulai, diakhiri manajer lain tepat saat penggantinya dibatalkan: tetap berakhir."""
    from services import price_approval_service as pas
    a, b = uid("pra"), uid("pra")
    await db.price_approvals.insert_one({"id": a, "status": "approved", "superseded_by": b, "valid_until": "2027-01-31T23:59:59", "valid_until_semula": "2027-12-31", "entity_id": KSC,
                                         "customer_id": "c", "product_id": "p"})
    asli = pas.db

    class Koleksi:
        def __init__(self, k):
            self.k = k

        def __getattr__(self, n):
            return getattr(self.k, n)

        async def update_one(self, *x, **y):
            await self.k.update_one({"id": a, "status": "approved"}, {"$set": {"status": "revoked", "revoked_by_name": "Manajer lain"}})
            return await self.k.update_one(*x, **y)

    class Basis:
        def __getitem__(self, n):
            return Koleksi(asli[n])
    monkeypatch.setattr(pas, "db", Basis())
    n = await pas.hidupkan_yang_digantikan(b)
    x = await db.price_approvals.find_one({"id": a})
    assert x["status"] == "revoked" and n == 0


async def test_harga_khusus_yang_digantikan_tetap_hidup_lagi(db):
    from services import price_approval_service as pas
    b, ids = uid("pra"), []
    for st in ("superseded", "approved"):
        ids.append(uid("pra"))
        await db.price_approvals.insert_one({"id": ids[-1], "status": st, "superseded_by": b, "valid_until": "2027-01-31", "valid_until_semula": "2027-12-31", "entity_id": KSC})
    assert await pas.hidupkan_yang_digantikan(b) == 2
    async for x in db.price_approvals.find({"id": {"$in": ids}}):
        assert (x["status"], x["valid_until"]) == ("approved", "2027-12-31") and "superseded_by" not in x


async def test_uang_muka_berubah_tidak_ditimpa(d):  # noqa: F811
    """Uang mukanya dikunci selama dibatalkan. Bila statusnya tetap berubah, tulisannya tidak menimpa."""
    from services import pembatalan_dokumen as pdok
    did, _b, _a = await maju(d, "cair_pd")
    db = d["db"]
    x = await db.cash_advances.find_one({"id": did}, {"_id": 0})
    await db.cash_advances.update_one({"id": did}, {"$set": {"status": "settled"}})
    await pdok._tulis_cair_pd(x, {"jenis": "cair_pd", "butir": "", "alasan": "uji", "tgl": "", "nominal": 1, "kas": [x["disbursement"]["cash_txn_id"]], "pelaku": {"id": "u", "name": "U"}})
    assert (await db.cash_advances.find_one({"id": did}))["status"] == "settled"


# ═══ PO lahir membawa lini dan papan tahapnya ═════════════════════════════════════════════════════════════════════════
@pytest.mark.parametrize("pintu", [_lewat_form, _lewat_permintaan, _lewat_penawaran])
async def test_po_membawa_lini_dan_papan_tahap(klien, kepala_admin, db, pintu):
    w = await dunia(db)
    pid = await barang(db, line_code="woven")
    await kontrak(db, w, pid, harga=50_000, per="yard")
    po = await db.purchase_orders.find_one({"id": (await pintu(klien, kepala_admin, db, w, pid, 400, "yard"))["id"]})
    assert po["line_codes"] == ["woven"] and [i["line_code"] for i in po["items"]] == ["woven"] and po["stage_progress"] == []


async def test_revisi_po_mengikuti_lini_barang_barunya(klien, kepala_admin, db):
    w = await dunia(db)
    a, b = await barang(db, line_code="woven"), await barang(db, line_code="knit")
    await kontrak(db, w, a, harga=50_000, per="yard")
    po = await _lewat_form(klien, kepala_admin, db, w, a, 400, "yard")
    r = await klien.post(f"/api/purchase-orders/{po['id']}/amend", headers=kepala_admin, json={"reason": "tambah kain rajut", "items": [
        {"product_id": p, "quantity": 400, "unit": "yard", "price": 50_000} for p in (a, b)]})
    assert r.status_code == 200, r.text
    kini = await db.purchase_orders.find_one({"id": po["id"]})
    assert [i["line_code"] for i in kini["items"]] == ["woven", "knit"] and kini["line_codes"] == ["knit", "woven"]


# ═══ Nominal minus ════════════════════════════════════════════════════════════════════════════════════════════════════
@pytest.mark.parametrize("nilai", ["-1", "0", "NaN", "Infinity"])
async def test_setoran_gaji_harus_lebih_dari_nol(klien, kepala_admin, db, nilai):
    r = await klien.post("/api/hr/payroll/remittances", headers={**kepala_admin, "X-Entity-Id": KSC, "Content-Type": "application/json"},
                         content=json.dumps({"kind": "bpjs", "period": "2026-10", "amount": "@", "paid_date": "2026-11-10"}).replace('"@"', nilai))
    assert r.status_code >= 400, r.text   # NaN: penolakannya sendiri belum bisa ditulis sebagai JSON (500); yang dijaga di sini tidak ada yang tersimpan
    assert await db.hr_statutory_remittances.count_documents({"entity_id": KSC, "period": "2026-10"}) == 0
    assert await db.cash_transactions.count_documents({"ref_type": "statutory_remittance"}) == 0


async def test_masukan_gaji_minus_sah_yang_bukan_angka_ditolak(klien, kepala_admin, db):
    h = {**kepala_admin, "X-Entity-Id": KSC, "Content-Type": "application/json"}
    emp = uid("emp")
    await db.hr_employees.insert_one({"id": emp, "name": "Uji Minus", "entity_id": KSC, "status": "active", "employee_no": emp})
    isi = json.dumps({"employee_id": emp, "component_code": "KOMISI", "pay_period": "2026-12", "amount": "@", "reason": "kelebihan bulan lalu"})
    r = await klien.post("/api/hr/payroll/inputs", headers=h, content=isi.replace('"@"', "-250000"))
    assert r.status_code == 200 and r.json()["amount"] == -250_000, r.text
    for buruk in ("NaN", "Infinity", "0"):
        r = await klien.post("/api/hr/payroll/inputs", headers=h, content=isi.replace('"@"', buruk))
        assert r.status_code >= 400, (buruk, r.status_code, r.text)
    assert await db.hr_pay_inputs.count_documents({"employee_id": emp}) == 1
