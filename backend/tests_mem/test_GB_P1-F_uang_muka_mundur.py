"""P1-F (lanjutan) — kelebihan bayar yang sudah menjadi uang muka pemasok ikut mundur saat pembayaran asalnya dibatalkan.

Dulu: tagihan 600 rb dibayar lunas, nilainya turun ke 500 rb, kelebihan 100 rb dijadikan uang muka lewat kasus. Pembayarannya
dibatalkan → uangnya kembali 600 rb, tetapi uang muka 100 rb tetap ada, dan hutang di buku besar 600 rb sedangkan tagihannya 500 rb.
Kini: uang muka yang belum dipakai ikut ditarik; yang sudah dipakai menahan pembatalan dengan nama dokumen pemakainya.
"""
import asyncio

import pytest

from pembantu_g7t3 import dunia_uang, jalan, ku, mati_tiap_titik, serempak  # noqa: F401
from test_GB_G7T_titik_mati import mesin  # noqa: F401

pytestmark = pytest.mark.anyio
KSC = ku.KSC
NILAI = {"bank": 0, "2-1100": -500_000, "1-1400": 0, "hutang_dok": 500_000, "um_buku": 0, "um_tersedia": 0, "um_kartu": 0}


async def _tagihan(db, m, w, s, nilai):
    from services import gl_service as gl
    b = ku._tagihan(m, w, nilai)
    await db.vendor_bills.update_one({"id": b}, {"$set": {"supplier_id": s}})
    assert await gl.post_vendor_bill(await db.vendor_bills.find_one({"id": b}, {"_id": 0}))
    return b


async def _nilai_turun(db, b, n):
    from services import gl_service as gl
    await db.vendor_bills.update_one({"id": b}, {"$inc": {"grand_total": -n, "dpp_amount": -n}})
    await gl._insert_entry(lines=[{"account_code": "2-1100", "debit": n, "credit": 0.0}, {"account_code": "5-9000", "debit": 0.0, "credit": n}],
                           description="nilai tagihan turun", date=ku.hari(), source_type="uji_turun", source_id=b, entity_id=KSC, created_by="uji")


async def _buku(db, s):
    from services import gl_service as gl
    from services import supplier_advance_service as sas
    from services.vendor_bill_service import bill_financials
    out = {"bank": sum([(1 if k["direction"] == "in" else -1) * k["amount"] async for k in db.cash_transactions.find(
        {"status": {"$ne": "void"}, "entity_id": KSC})])}
    for a in ("2-1100", "1-1400"):
        out[a] = await gl.accounts_balance_cents([a], KSC) / 100
    out["hutang_dok"] = sum([bill_financials(b)["outstanding"] async for b in db.vendor_bills.find({"supplier_id": s})])
    out["um_buku"] = await sas.sisa_pemasok(KSC, s)
    out["um_tersedia"] = (await sas.uang_muka_tersedia(KSC, s))["tersedia"]
    out["um_kartu"] = (await db.suppliers.find_one({"id": s}))["advance_balance"]
    return out


class Cerita:
    """Satu tagihan yang kelebihan bayarnya 100 rb sudah menjadi uang muka, lewat `jalur` yang diminta."""

    def __init__(self, klien, kepala, db, w):
        self.klien, self.h, self.db, self.w, self.m = klien, {**kepala, "X-Entity-Id": KSC}, db, w, serempak(db)

    async def pos(self, jalan_, isi, kode=200):
        r = await self.klien.post(f"/api{jalan_}", headers=self.h, json=isi)
        assert r.status_code == kode, r.text
        return r.json()

    async def siap(self, jalur):
        m, w, db = self.m, self.w, self.db
        self.jalur, self.cb = jalur, None
        self.s = ku.uid("sup")
        m.suppliers.insert_one({**m.suppliers.find_one({"id": w["sup"]}, {"_id": 0}), "id": self.s, "code": self.s[-8:].upper(),
                                "name": "Pemasok " + self.s[-6:], "advance_balance": 0})
        if jalur == "potongan":   # dilunasi dari uang muka yang dibayar lebih dulu
            await jalan(self.klien, self.h, ku._bayar_di_muka(m, w, self.s))
        self.nol = await _buku(db, self.s)
        self.b = await _tagihan(db, m, w, self.s, 500_000 if jalur == "putusan" else 600_000)
        if jalur == "kontrabon":
            self.cb = (await self.pos("/contra-bons", {"supplier_id": self.s, "entity_id": KSC, "bills": [{"bill_id": self.b}]}))["id"]
            await db.contra_bons.update_one({"id": self.cb}, {"$set": {"status": "approved"}})
            await self.pos(f"/contra-bons/{self.cb}/pay", ku._bayar_isi(w, 600_000))
            self.pay = (await db.contra_bons.find_one({"id": self.cb}))["payments"][0]["id"]
        else:
            isi = {**ku._bayar_isi(w, 0), "potongan_uang_muka": 600_000} if jalur == "potongan" else ku._bayar_isi(w, 600_000)
            if jalur == "putusan":
                isi["variance"] = {"kind": "ap_advance", "reason_code": "supplier_advance", "note": "transfer lebih"}
            await self.pos(f"/vendor-bills/{self.b}/pay", isi)
            self.pay = (await db.vendor_bills.find_one({"id": self.b}))["payments"][0]["id"]
        if jalur != "putusan":
            await _nilai_turun(db, self.b, 100_000)
            self.kasus = await jalan(self.klien, self.h, ku._kasus("lebih_bayar_supplier", 100_000, supplier_id=self.s))
            await self.pos(f"/finance-cases/{self.kasus}/resolve", {"action": "uang_muka_supplier", "reason_code": "supplier_advance",
                                                                    "supplier_id": self.s, "amount": 100_000})
        return self

    async def pakai(self, nominal=60_000):
        """Uang mukanya dipotongkan ke tagihan lain (di jalur `potongan` habiskan dulu sisa uang muka yang lebih tua)."""
        lebih = 400_000 if self.jalur == "potongan" else 0
        self.nilai2 = nominal + lebih
        self.b2 = await _tagihan(self.db, self.m, self.w, self.s, self.nilai2)
        await self.pos(f"/vendor-bills/{self.b2}/pay", {**ku._bayar_isi(self.w, 0), "potongan_uang_muka": self.nilai2})
        d = await self.db.vendor_bills.find_one({"id": self.b2})
        self.pay2 = d["payments"][0]["id"]
        return d["bill_number"]

    async def batal(self):
        if self.cb:
            return await self.klien.post(f"/api/contra-bons/{self.cb}/payments/{self.pay}/void", headers=self.h, json={"note": "salah rekening"})
        return await self.klien.post(f"/api/vendor-bills/{self.b}/payments/{self.pay}/void", headers=self.h, json={"notes": "salah rekening"})

    async def buku(self):
        kini = await _buku(self.db, self.s)
        return {k: round(v - self.nol[k], 2) for k, v in kini.items()}

    async def bersih(self):
        """Tidak ada penahan atau pembalik yang tertinggal."""
        assert not await self.db.vendor_bills.count_documents({"supplier_id": self.s, "$or": [
            {"kelebihan_ditahan": {"$exists": True}}, {"saga_lock": {"$exists": True}}]})
        assert not await self.db.finance_cases.count_documents({"uang_muka_ditarik.selesai": False})
        assert not await self.db.cash_transactions.count_documents({"voiding": True})


@pytest.fixture
def cerita(klien, kepala_admin, db, dunia_uang):  # noqa: F811
    return Cerita(klien, kepala_admin, db, dunia_uang)


@pytest.mark.parametrize("jalur", ["kasus", "kontrabon", "potongan", "putusan"])
async def test_uang_muka_yang_belum_dipakai_ikut_mundur(jalur, cerita, db):
    c = await cerita.siap(jalur)
    r = await c.batal()
    assert r.status_code == 200, r.text
    assert await c.buku() == NILAI
    await c.bersih()
    b = await db.vendor_bills.find_one({"id": c.b})
    assert b["amount_paid"] == 0 and not b.get("kelebihan_dipakai") and "uang muka Rp" in b["timeline"][-1]["note"]
    if jalur == "putusan":
        assert (await db.payment_variance_decisions.find_one({"bill_id": c.b}))["status"] == "reversed"
        assert await db.cash_transactions.count_documents({"ref_id": c.b, "status": "void"}) == 2
    else:
        k = await db.finance_cases.find_one({"id": c.kasus})
        assert k["status"] == "resolved" and k["uang_muka_ditarik"]["selesai"] and k["timeline"][-1]["event"] == "uang_muka_ditarik"
        assert await db.journal_entries.count_documents({"source_type": "finance_case_reversal", "source_id": {"$regex": f"^{c.kasus}:"}}) == 1


@pytest.mark.parametrize("jalur", ["kasus", "kontrabon", "potongan", "putusan"])
async def test_uang_muka_yang_sudah_dipakai_menahan_pembatalan(jalur, cerita, db):
    c = await cerita.siap(jalur)
    nomor = await c.pakai()
    awal, bon = await c.buku(), await db.vendor_bills.find_one({"id": c.b})
    r = await c.batal()
    assert r.status_code == 409 and nomor in r.json()["detail"], r.text
    assert await c.buku() == awal
    await c.bersih()
    assert (await db.vendor_bills.find_one({"id": c.b}))["payments"] == bon["payments"]
    # Pemakaiannya dibatalkan di dokumennya → pembayaran asalnya bisa dibatalkan.
    await c.pos(f"/vendor-bills/{c.b2}/payments/{c.pay2}/void", {"notes": "salah tagihan"})
    assert (await c.batal()).status_code == 200
    assert await c.buku() == {**NILAI, "2-1100": -500_000 - c.nilai2, "hutang_dok": 500_000 + c.nilai2}


async def test_pengembalian_dana_ikut_dihitung_sebagai_pemakaian(cerita, db):
    c = await cerita.siap("kasus")
    k = await jalan(c.klien, c.h, ku._kasus("lebih_bayar_supplier", 40_000, supplier_id=c.s))
    await c.pos(f"/finance-cases/{k}/resolve", {"action": "terima_refund_supplier", "reason_code": "supplier_advance", "supplier_id": c.s,
                                                "amount": 40_000, "bank_account_id": c.w["BANK"], "account_id": c.w["BANK"]})
    r = await c.batal()
    assert r.status_code == 409 and (await db.finance_cases.find_one({"id": k}))["number"] in r.json()["detail"], r.text
    await c.bersih()


async def test_pembayaran_lain_di_tagihan_yang_sama_menunjuk_pembayaran_asalnya(cerita, db):
    c = await cerita.siap("putusan")
    adv = await db.cash_transactions.find_one({"ref_type": "ap_advance", "ref_id": c.b})
    await db.vendor_bills.update_one({"id": c.b}, {"$push": {"payments": {"id": "pay_lain", "amount": 1000, "method": "transfer"}}})
    r = await c.klien.post(f"/api/vendor-bills/{c.b}/payments/pay_lain/void", headers=c.h, json={"notes": "salah rekening"})
    assert r.status_code == 409 and adv["number"] in r.json()["detail"], r.text


async def test_kelebihan_baru_tidak_dicatat_selagi_pembayarannya_dibatalkan(cerita, db):
    """Kasus lain tidak boleh menandai kelebihan yang sedang ditarik (tagihannya ditahan pembatalan)."""
    from services import supplier_advance_service as sas
    c = await cerita.siap("kasus")
    await db.vendor_bills.update_one({"id": c.b}, {"$set": {"kelebihan_ditahan": "pay_x"}, "$inc": {"amount_paid": 50_000}})
    with pytest.raises(sas.KelebihanTidakAda):
        await sas.pakai_kelebihan(KSC, c.s, "Pemasok", 50_000, "kasus:lain:uang_muka")
    r = await c.batal()
    assert r.status_code == 409, r.text


async def test_kasus_lama_tanpa_tanda_di_tagihan_yang_ditunjuknya(cerita, db):
    c = await cerita.siap("kasus")
    await db.vendor_bills.update_one({"id": c.b}, {"$unset": {"kelebihan_dipakai": ""}})
    await db.finance_cases.update_one({"id": c.kasus}, {"$set": {"source": {"kind": "vendor_bill", "id": c.b}},
                                                       "$unset": {"resolution_intent.steps.kelebihan_bayar": ""}})
    assert (await c.batal()).status_code == 200
    assert await c.buku() == NILAI


async def test_pembayaran_yang_tidak_menanggung_kelebihan_tetap_seperti_biasa(cerita, db):
    """Dibayar dua kali (100 rb lalu sisanya): yang dibatalkan 100 rb → kelebihannya hilang, uang mukanya ikut ditarik; pembayaran
    di tagihan lain pemasok yang sama tidak menyentuhnya."""
    c = await cerita.siap("kasus")
    b2 = await _tagihan(db, c.m, c.w, c.s, 300_000)
    await c.pos(f"/vendor-bills/{b2}/pay", ku._bayar_isi(c.w, 300_000))
    p2 = (await db.vendor_bills.find_one({"id": b2}))["payments"][0]["id"]
    await c.pos(f"/vendor-bills/{b2}/payments/{p2}/void", {"notes": "salah rekening"})
    assert (await c.buku())["um_tersedia"] == 100_000
    assert "uang_muka_ditarik" not in await db.finance_cases.find_one({"id": c.kasus})


@pytest.mark.parametrize("jalur", ["kasus", "putusan"])
async def test_batal_dan_pakai_bersamaan(jalur, cerita, db):
    c = await cerita.siap(jalur)
    c.b2 = await _tagihan(db, c.m, c.w, c.s, 300_000)
    r1, r2 = await asyncio.gather(c.batal(), c.klien.post(f"/api/vendor-bills/{c.b2}/pay", headers=c.h, json={
        **ku._bayar_isi(c.w, 0), "potongan_uang_muka": 100_000}))
    assert sorted((r1.status_code == 200, r2.status_code == 200)) == [False, True], (r1.text, r2.text)
    k = await c.buku()
    assert k["2-1100"] == -k["hutang_dok"] and k["1-1400"] == k["um_buku"] == k["um_tersedia"] == 0, k
    await c.bersih()


@pytest.mark.parametrize("jalur", ["tagihan", "putusan", "potongan", "kontrabon"])
async def test_mati_di_tiap_tulisan(jalur, klien, kepala_admin, db, dunia_uang, mesin, monkeypatch):  # noqa: F811
    await mati_tiap_titik(f"mundur_{jalur}", klien, kepala_admin, db, dunia_uang, mesin, monkeypatch)


async def test_kasnya_tidak_jadi_dibalik_uang_mukanya_utuh(cerita, db, monkeypatch):
    from services import kas_void_klaim as kvk
    c = await cerita.siap("kasus")
    awal = await c.buku()

    async def gagal(*_a, **_k):
        raise kvk.KasTidakDibatalkan("uji: pembaliknya gagal")
    with monkeypatch.context() as mp:
        mp.setattr(kvk, "batalkan", gagal)
        assert (await c.batal()).status_code == 409
    assert await c.buku() == awal
    await c.bersih()
    assert (await c.batal()).status_code == 200


async def test_uang_mukanya_gagal_ditarik_sesudah_kasnya_dibalik_diteruskan(cerita, db, monkeypatch):
    """Kasnya sudah dibalik: tagihannya tetap terkunci dan uang mukanya tidak bisa dipakai sampai pelanjut menuntaskannya."""
    from services import gl_service as gl
    from services import niat
    c = await cerita.siap("kasus")

    async def gagal(*_a, **_k):
        raise RuntimeError("uji: jurnal kasus gagal")
    with monkeypatch.context() as mp:
        mp.setattr(gl, "reverse_document", gagal)
        r = await c.batal()
    assert r.status_code == 409 and "diteruskan otomatis" in r.json()["detail"], r.text
    assert (await c.buku())["um_tersedia"] == 0 == (await c.buku())["um_buku"]
    await db.vendor_bills.update_one({"id": c.b}, {"$set": {"saga_lock.started_at": niat.batas_basi(niat.BASI_MENIT + 1)}})
    await niat.lanjutkan_kunci("vendor_bills", c.b)
    assert await c.buku() == NILAI
    await c.bersih()
