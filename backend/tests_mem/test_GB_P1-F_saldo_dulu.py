"""P1-F — saldo dulu, baru uang: aksi kasus keuangan yang memakai titipan pelanggan, titipan bank, atau uang muka pemasok
mengurangi saldonya lebih dulu; yang kalah ditolak tanpa kas, tanpa pelunasan, dan tanpa penyelesaian tertunda. Titipan
pelanggan selalu berkurang dengan tanda langkah, jadi keputusan yang diteruskan tidak mengurangi dua kali."""
from __future__ import annotations

import pytest
from fastapi import HTTPException

from pembantu_g7t3 import dunia_uang, jalan, ku, mati_tiap_titik, serempak  # noqa: F401
from test_GB_G7T_titik_mati import mesin  # noqa: F401

pytestmark = pytest.mark.anyio
KSC = ku.KSC


async def _kirim(klien, h, jalur, isi):
    return await klien.post("/api" + jalur, headers={**h, "X-Entity-Id": KSC}, json=isi)


def _sela(monkeypatch, fungsi):
    """`fungsi()` dijalankan sesudah pemeriksaan kasus lolos dan sebelum efek pertamanya: orang lain lebih dulu."""
    from services import finance_case_actions as acts
    asli = acts.execute

    async def _exec(*a, **k):
        await fungsi()
        return await asli(*a, **k)
    monkeypatch.setattr(acts, "execute", _exec)


async def _bersih(db, kasus, c=None):
    """Kasus kembali seperti sebelum diselesaikan: tidak ada kas, pelunasan, atau penyelesaian tertunda."""
    d = await db.finance_cases.find_one({"id": kasus}, {"_id": 0})
    assert d["status"] == "open" and "resolution_intent" not in d, d.get("resolution_intent")
    assert await db.cash_transactions.count_documents({"ref_id": kasus}) == 0
    assert await db.sales_orders.count_documents({"payments.receipt_id": kasus}) == 0


async def _pesanan(db, cus, total=600_000):
    i = ku.uid("so")
    await db.sales_orders.insert_one({"id": i, "number": i.upper(), "entity_id": KSC, "customer_id": cus, "customer_name": "Toko",
                                      "grand_total": total, "status": "confirmed", "payments": [], "paid_total": 0.0, "created_at": ku.kini()})
    return i


@pytest.mark.parametrize("aksi", ["refund_pelanggan", "alokasi_uang_muka"])
async def test_titipan_pelanggan_habis_di_sela(aksi, klien, kepala_admin, db, dunia_uang, monkeypatch):  # noqa: F811
    m = serempak(db)
    cus = ku._toko(m, deposit_balance=80_000.0, titipan_per_pt={KSC: 80_000.0}, titipan_rev=1)
    k = await jalan(klien, kepala_admin, ku._kasus("refund_pelanggan" if aksi == "refund_pelanggan" else "bayar_dobel", 80_000, customer_id=cus))
    so = await _pesanan(db, cus)

    async def orang_lain():
        await db.customers.update_one({"id": cus}, {"$set": {"deposit_balance": 0.0, f"titipan_per_pt.{KSC}": 0.0}, "$inc": {"titipan_rev": 1}})
    _sela(monkeypatch, orang_lain)
    r = await _kirim(klien, kepala_admin, f"/finance-cases/{k}/resolve", {
        "action": aksi, "customer_id": cus, "amount": 80_000, "account_id": dunia_uang["KAS"], "reason_code": "customer_refund_request"
        if aksi == "refund_pelanggan" else "case_duplicate_payment", "allocations": [{"order_id": so, "amount": 80_000}]})
    assert r.status_code == 409, r.text
    await _bersih(db, k)


async def test_titipan_bank_dipakai_di_sela(klien, kepala_admin, db, dunia_uang, monkeypatch):  # noqa: F811
    """Titipan yang sebagian sedang dibagi ke pesanan (`pending`) tidak bisa dikembalikan utuh ke pengirimnya."""
    c = await jalan(klien, kepala_admin, ku.siap_titip_batal(serempak(db), dunia_uang))
    k = (await _kirim(klien, kepala_admin, "/finance-cases", {"case_type": "dana_tak_dikenal", "amount": 1_000_000, "entity_id": KSC,
                                                              "source": {"kind": "bank_holding", "id": c["id"], "label": "uji"}})).json()["id"]

    async def orang_lain():
        await db.bank_statement_lines.update_one({"id": c["id"]}, {"$push": {"holding_allocated": {"id": "x", "amount": 400_000, "status": "pending",
                                                                                                    "gl_status": ""}}})
    _sela(monkeypatch, orang_lain)
    r = await _kirim(klien, kepala_admin, f"/finance-cases/{k}/resolve", {"action": "refund_titipan", "amount": 1_000_000,
                                                                          "reason_code": "case_identified_owner"})
    assert r.status_code in (400, 409) and "Rp 600.000" in r.text, r.text
    await _bersih(db, k)
    assert (await db.bank_statement_lines.find_one({"id": c["id"]}))["holding_remaining"] == 1_000_000


async def test_uang_muka_pemasok_habis_di_sela(klien, kepala_admin, db, dunia_uang, monkeypatch):  # noqa: F811
    c = await jalan(klien, kepala_admin, ku.siap_kasus_refund_pemasok(serempak(db), dunia_uang))

    async def orang_lain():
        await db.suppliers.update_one({"id": c["w"]["sup"]}, {"$set": {"advance_balance": 0}})
    _sela(monkeypatch, orang_lain)
    r = await _kirim(klien, kepala_admin, f"/finance-cases/{c['id']}/resolve", {
        "action": "terima_refund_supplier", "reason_code": "supplier_advance", "supplier_id": c["w"]["sup"], "amount": 80_000, "account_id": dunia_uang["BANK"]})
    assert r.status_code == 409, r.text
    await _bersih(db, c["id"])


async def test_kas_ditolak_saldo_kembali_lalu_bisa_diulang(klien, kepala_admin, db, dunia_uang, monkeypatch):  # noqa: F811
    from services import cash_ledger
    c = await jalan(klien, kepala_admin, ku.siap_kasus_uang_muka(serempak(db), dunia_uang))
    asli = cash_ledger.create_cash

    async def tolak(**k):
        raise cash_ledger.CashRejected("Rekening ini sedang diopname.")
    isi = {"action": "refund_pelanggan", "reason_code": "customer_refund_request", "customer_id": c["cus"], "amount": 80_000, "account_id": dunia_uang["KAS"]}

    async def titipan():
        return (await db.customers.find_one({"id": c["cus"]}))["deposit_balance"]
    for _ in range(2):   # ditolak dua kali: titipannya selalu kembali utuh
        monkeypatch.setattr(cash_ledger, "create_cash", tolak)
        r = await _kirim(klien, kepala_admin, f"/finance-cases/{c['id']}/resolve", isi)
        assert r.status_code == 409 and "diopname" in r.text, r.text
        await _bersih(db, c["id"])
        assert await titipan() == 500_000
    monkeypatch.setattr(cash_ledger, "create_cash", asli)
    r = await _kirim(klien, kepala_admin, f"/finance-cases/{c['id']}/resolve", isi)
    assert r.status_code == 200 and r.json()["status"] == "resolved", r.text
    assert await titipan() == 420_000 and await db.cash_transactions.count_documents({"ref_id": c["id"]}) == 1


async def test_pelunasan_kedua_ditolak_yang_pertama_dicabut(klien, kepala_admin, db, dunia_uang, monkeypatch):  # noqa: F811
    from services import ar_allocation_service as aas
    cus = ku._toko(serempak(db), deposit_balance=300_000.0, titipan_per_pt={KSC: 300_000.0}, titipan_rev=1)
    k = await jalan(klien, kepala_admin, ku._kasus("bayar_dobel", 300_000, customer_id=cus))
    a, b = await _pesanan(db, cus), await _pesanan(db, cus)
    asli = aas.allocate

    async def allocate(**kw):
        if kw["order_id"] == b:
            raise HTTPException(status_code=409, detail="Sisa tagihannya baru berubah.")
        return await asli(**kw)
    monkeypatch.setattr(aas, "allocate", allocate)
    r = await _kirim(klien, kepala_admin, f"/finance-cases/{k}/resolve", {
        "action": "alokasi_uang_muka", "customer_id": cus, "reason_code": "case_duplicate_payment",
        "allocations": [{"order_id": a, "amount": 100_000}, {"order_id": b, "amount": 200_000}]})
    assert r.status_code == 409, r.text
    await _bersih(db, k)
    assert (await db.customers.find_one({"id": cus}))["deposit_balance"] == 300_000
    assert (await db.sales_orders.find_one({"id": a}))["paid_total"] == 0


@pytest.mark.parametrize("nama", ["kasus_uang_muka", "kasus_titipan_kembali", "kasus_refund_pemasok"])
async def test_mati_di_tiap_tulisan(nama, klien, kepala_admin, db, dunia_uang, mesin, monkeypatch):  # noqa: F811
    await mati_tiap_titik(nama, klien, kepala_admin, db, dunia_uang, mesin, monkeypatch)


# ── tanda langkah titipan ──
async def test_keputusan_selisih_diteruskan_titipan_berkurang_sekali(db):
    from services import customer_deposit_service as cds
    from services import payment_variance_service as pvs
    cus = ku._toko(serempak(db), deposit_balance=100_000.0, titipan_per_pt={KSC: 100_000.0}, titipan_rev=1)
    d = {"id": ku.uid("pvd"), "customer_id": cus, "entity_id": KSC}

    async def titipan():
        return (await db.customers.find_one({"id": cus}))["deposit_balance"]
    # proses mati sesudah titipan berkurang, sebelum penandanya di dokumen keputusan tertulis → langkah yang sama diulang
    t1 = await pvs._pakai_titipan(d, f"{d['id']}:so", False, 60_000)
    assert await pvs._pakai_titipan(d, f"{d['id']}:so", False, 60_000) == t1 and await titipan() == 40_000
    assert await pvs._titipan_terpakai(d, f"{d['id']}:so", False)
    # ditolak → kembali sekali; pemakaian berikutnya tidak dianggap sudah dikurangi
    for _ in range(2):
        await cds.ubah(cus, KSC, 60_000, sekali=f"{t1}:kembali")
    assert await titipan() == 100_000 and not await pvs._titipan_terpakai(d, f"{d['id']}:so", False)
    assert await pvs._pakai_titipan(d, f"{d['id']}:so", False, 60_000) != t1 and await titipan() == 40_000


@pytest.mark.parametrize("sempat", [False, True])
async def test_kwitansi_gagal_lahir_hanya_mengembalikan_yang_diambil(sempat, db):
    from services import ar_receipt_service as ar
    cus = ku._toko(serempak(db), deposit_balance=100_000.0, titipan_per_pt={KSC: 100_000.0}, titipan_rev=1)
    rc = ku.uid("rc")
    if sempat:
        await ar._adjust_deposit(cus, -30_000, KSC, sekali=f"{rc}:pakai")
    for _ in range(2):
        await ar._rollback_unfinished_receipt(rc, None, cus, 30_000, KSC)
    assert (await db.customers.find_one({"id": cus}))["deposit_balance"] == 100_000
