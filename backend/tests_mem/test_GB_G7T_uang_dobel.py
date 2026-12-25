"""G7-T — uang yang dicatat ulang orangnya selagi prosesnya terhenti: pelanjut tidak menuntaskan yang pertama sendiri,
ia menunggu orang (Lanjutkan = memang dua uang, Batalkan = uang yang sama)."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException

from core_utils import now_iso
from test_GB_G7T_titik_mati import ABAIKAN, BANK, KSC, TULIS, Mati, _tuakan, dunia, toko  # noqa: F401

pytestmark = pytest.mark.anyio


@pytest.fixture
def putus(monkeypatch):
    """`putus["di"] = (koleksi, n)` → prosesnya mati tepat sebelum tulisan ke-n ke koleksi itu; sesudahnya tidak ada tulisan."""
    import mongomock_motor
    s = {"di": None, "n": 0}
    for nama in TULIS:
        asli = getattr(mongomock_motor.AsyncMongoMockCollection, nama)

        async def bungkus(self, *a, _asli=asli, **kw):
            if s["di"] and self.name not in ABAIKAN:
                s["n"] += self.name == s["di"][0]
                if s["n"] >= s["di"][1]:
                    raise Mati()
            return await _asli(self, *a, **kw)
        monkeypatch.setattr(mongomock_motor.AsyncMongoMockCollection, nama, bungkus)
    return s


async def _mati(putus, di, kerja):
    putus.update(di=di, n=0)
    try:
        await kerja
    except BaseException:  # noqa: BLE001 — `Mati` terbungkus kelompok galat oleh lapisan aplikasi
        return
    finally:
        putus["di"] = None
    raise AssertionError("tidak sempat mati")


def _titip(rek, ref, jumlah=70_000):
    return {"customer_id": "cus_g7tm", "entity_id": KSC, "amount": jumlah, "method": "transfer", "account_id": rek, "reference_no": ref,
            "jadikan_titipan": True, "allocations": []}


async def _titipan_mati_lalu_diisi_ulang(klien, h, db, rek, putus, di, *, ref_kedua=""):
    ref = f"BCA{uuid.uuid4().hex[:10]}"
    await _mati(putus, di, klien.post("/api/ar-receipts", headers={**h, "Idempotency-Key": f"a{ref}"}, json=_titip(rek, ref)))
    await _tuakan(db)
    r = await klien.post("/api/ar-receipts", headers={**h, "Idempotency-Key": f"b{ref}"}, json=_titip(rek, ref_kedua or ref))
    assert r.status_code == 200, r.text
    n = await db.niat_transaksi.find_one({"isi.payload.reference_no": ref, "gl_status": "pending"}, {"_id": 0})
    return ref, r.json(), n


async def _uang(db, ref):
    rc = await db.ar_receipts.find({"reference_no": ref, "status": {"$ne": "void"}}, {"_id": 0}).to_list(None)
    kas = await db.cash_transactions.find({"ref_id": {"$in": [r["id"] for r in rc]}, "status": {"$ne": "void"}}).to_list(None)
    return len(rc), [k["amount"] for k in kas]


async def _baris(klien, h, niat_id):
    r = await klien.get("/api/finance/posting-failures?kind=niat_transaksi&page_size=200", headers=h)
    return next(x for x in r.json()["items"] if x["id"] == niat_id)


@pytest.mark.parametrize("di", [("ar_receipts", 1), ("cash_transactions", 1), ("journal_entries", 1), ("cash_transactions", 2)], ids=str)
async def test_titipan_dicatat_ulang_menunggu_orang_lalu_dibatalkan(klien, kepala_admin, db, toko, putus, di):
    from services import niat
    await db.customers.update_one({"id": "cus_g7tm"}, {"$set": {"deposit_balance": 0, "titipan_per_pt": {}}})
    ref, kedua, n = await _titipan_mati_lalu_diisi_ulang(klien, kepala_admin, db, toko, putus, di)
    hasil = await niat.sapu()
    assert any(kedua["number"] in x["galat"] for x in hasil["sisa"]), hasil
    b = await _baris(klien, kepala_admin, n["id"])
    assert b["dobel"] and b["bisa_batal"] and not b["terhenti"] and kedua["number"] in b["error"]
    assert (await niat.sapu())["ditemukan"] == 0   # menunggu orang: tidak dicoba lagi sendiri
    jurnal = await db.journal_entries.count_documents({"entity_id": KSC})
    for kas in await db.cash_transactions.find({"ref_id": n["doc_id"], "gl_status": "pending"}).to_list(None):   # kasnya ikut menunggu
        r = await klien.post(f"/api/finance/posting-failures/cash_transaction/{kas['id']}/retry", headers=kepala_admin)
        assert r.status_code == 409 and "bagian dari pembayaran" in r.text, r.text
    assert await db.journal_entries.count_documents({"entity_id": KSC}) == jurnal
    r = await klien.post(f"/api/finance/posting-failures/niat_transaksi/{n['id']}/batalkan", headers=kepala_admin)
    assert r.status_code == 200, r.text
    assert await _uang(db, ref) == (1, [70_000])
    assert (await db.customers.find_one({"id": "cus_g7tm"}))["deposit_balance"] == 70_000
    assert (await db.niat_transaksi.find_one({"id": n["id"]}))["gl_status"] == "not_required"
    r = await klien.post(f"/api/finance/posting-failures/niat_transaksi/{n['id']}/batalkan", headers=kepala_admin)
    assert r.status_code == 404


async def test_titipan_memang_dua_uang_dilanjutkan_orang(klien, kepala_admin, db, toko, putus):
    ref, kedua, n = await _titipan_mati_lalu_diisi_ulang(klien, kepala_admin, db, toko, putus, ("cash_transactions", 1))
    jalur = f"/api/finance/posting-failures/niat_transaksi/{n['id']}/retry"
    r = await klien.post(jalur, headers=kepala_admin)   # sebabnya belum pernah ditunjukkan
    assert r.status_code == 409 and kedua["number"] in r.text
    r = await klien.post(jalur, headers=kepala_admin)
    assert r.status_code == 200, r.text
    assert await _uang(db, ref) == (2, [70_000, 70_000])


async def test_titipan_bernomor_referensi_lain_dituntaskan_sendiri(klien, kepala_admin, db, toko, putus):
    from services import niat
    ref, _, _n = await _titipan_mati_lalu_diisi_ulang(klien, kepala_admin, db, toko, putus, ("cash_transactions", 1), ref_kedua=f"LAIN{uuid.uuid4().hex[:8]}")
    assert not (await niat.sapu())["sisa"] and await _uang(db, ref) == (1, [70_000])


@pytest.mark.parametrize("jenis", ["manual", "petty_expense", "fund_transfer"])
async def test_kas_tanpa_induk_dicatat_ulang_menunggu_orang(klien, kepala_admin, db, dunia, monkeypatch, jenis):
    from services import cash_ledger, niat
    from services import gl_service as gl
    asli, jumlah = gl.post_cash_durable, 10_000 + int(uuid.uuid4().hex[:4], 16)

    async def catat(kategori="uji"):
        return await cash_ledger.create_cash(entity_id=KSC, direction="out", amount=jumlah, ref_type=jenis, ref_id=uuid.uuid4().hex[:10],
                                             account_id=BANK, txn_date=now_iso(), category=kategori, contra_account_code="6-1000", actor="uji")

    async def mati(*_a, **_k):
        raise Mati()
    for kategori, harap in (("uji lain", "posted"), ("uji", "failed")):
        monkeypatch.setattr(gl, "post_cash_durable", mati)
        with pytest.raises(Mati):
            await catat()
        monkeypatch.setattr(gl, "post_cash_durable", asli)
        await _tuakan(db)
        pertama = await db.cash_transactions.find_one({"amount": jumlah, "gl_status": "pending"})
        kedua = await catat(kategori)
        await niat.sapu()
        k = await db.cash_transactions.find_one({"id": pertama["id"]})
        assert k["gl_status"] == harap, k.get("gl_error")
        await _tuakan(db)
    assert kedua["number"] in k["gl_error"]
    r = await klien.post(f"/api/finance/posting-failures/cash_transaction/{k['id']}/retry", headers=kepala_admin)
    assert r.status_code == 200 and (await db.cash_transactions.find_one({"id": k["id"]}))["gl_status"] == "posted", r.text


async def test_uang_muka_pemasok_dibayar_lewat_dokumen_lain_menunggu_orang(klien, kepala_admin, db, dunia, putus):
    from services import niat

    async def ump():
        r = await klien.post("/api/supplier-prepayments", headers=kepala_admin, json={
            "pihak_jenis": "pemasok", "pihak_id": "sup_g7tm", "amount": 81_000, "alasan": "uji G7-T dobel"})
        i = r.json()["id"]
        await klien.post(f"/api/supplier-prepayments/{i}/submit", headers=kepala_admin)
        assert (await klien.post(f"/api/supplier-prepayments/{i}/approve", headers=kepala_admin)).json()["status"] == "approved"
        return i

    def bayar(i):
        return klien.post(f"/api/supplier-prepayments/{i}/pay", headers=kepala_admin,
                          json={"account_id": BANK, "txn_date": now_iso()[:10], "method": "transfer"})
    async def jurnal(i):
        return await db.journal_entries.count_documents({"source_id": {"$in": [x["id"] async for x in db.cash_transactions.find({"ref_id": i})]}})
    for di in (("cash_transactions", 1), ("journal_entries", 1), ("cash_transactions", 2), ("suppliers", 1)):
        await db.supplier_prepayments.delete_many({"amount": 81_000})
        a, b = await ump(), await ump()
        await _mati(putus, di, bayar(a))
        await _tuakan(db)
        sebelum = await jurnal(a)
        assert (await bayar(b)).status_code == 200
        await niat.sapu()
        d = await db.supplier_prepayments.find_one({"id": a})
        assert d["status"] == "approved" and "sudah tercatat di" in d["saga_lock"]["error"], (di, d)
        assert await jurnal(a) == sebelum, di
        r = await klien.post(f"/api/saga-locks/supplier_prepayments/{a}/resume", headers=kepala_admin)
        assert r.status_code == 200 and (await db.supplier_prepayments.find_one({"id": a}))["status"] == "paid", (di, r.text)
        assert await jurnal(a) == 1, di


async def test_dana_karyawan_yang_sama_sudah_cair_lewat_pengajuan_lain(db):
    from services import uang_dobel
    lalu = (datetime.now(timezone.utc) - timedelta(minutes=20)).isoformat()
    a, b, c = (f"ca_{uuid.uuid4().hex[:8]}" for _ in range(3))
    sama = {"entity_id": KSC, "total_amount": 500_000, "created_by_id": "usr_x", "created_by": "Rina"}
    kunci = {"action": "cash_advance_disburse", "token": "t", "started_at": lalu, "niat": {}}
    await db.cash_advances.insert_many([
        {"id": a, "status": "approved", "saga_lock": kunci, **sama},
        {"id": b, "number": "PD-LAIN", "status": "disbursed", "disbursement": {"disbursed_at": now_iso()}, **sama, "created_by_id": "usr_y"}])
    d = await db.cash_advances.find_one({"id": a}, {"_id": 0})
    await uang_dobel.periksa_kunci("cash_advances", d)   # pemegangnya orang lain: bukan uang yang sama
    await db.cash_advances.insert_one({"id": c, "number": "PD-SAMA", "status": "disbursed", "disbursement": {"disbursed_at": now_iso()}, **sama})
    with pytest.raises(HTTPException) as galat:
        await uang_dobel.periksa_kunci("cash_advances", d)
    assert galat.value.status_code == 409 and "PD-SAMA" in galat.value.detail
    d = await db.cash_advances.find_one({"id": a}, {"_id": 0})
    assert d["saga_lock"]["failed_at"] and d["saga_lock"]["dobel_dengan"] == c
    await uang_dobel.periksa_kunci("cash_advances", d)   # sebabnya sudah tertulis: orangnya boleh melanjutkan
