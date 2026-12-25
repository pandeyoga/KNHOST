"""G5-B putaran perbaikan 1 — butir 6 (tinjauan T6 I6-3, lintas G1-A): pengembalian dana pemasok lewat kasus
(`terima_refund_supplier`) ikut kunci kolam uang muka berversi yang sama dengan potongan (bayar tagihan, kontrabon, faktur
makloon) dan kembali/hangus UMP — tidak bisa melebihi uang muka tersedia saat serentak.

Pola `uang_muka_pemakaian.pesan`: PERIKSA membaca versi kolam SEBELUM sisa; NIAT penyelesaian (`resolution_intent`, sudah
dihitung pembaca lain sebagai pengurang) tertulis; lalu langkah pertama pelaksana menaikkan versi bersyarat. Kalah → niat
dicabut, 409, tanpa uang bergerak.

Fixture disisipkan langsung: pemasok `sup_r16*`, rekening `rek_r16`, tagihan terposting `vb_r16*`. Kasus & kontrabon lewat
API. Hitungan tangan: kasus "uang muka supplier" 500.000 → tersedia 500.000. Potongan kontrabon 500.000 dan pengembalian
kasus 500.000 serentak → hanya satu yang berhasil; buku pembantu pemasok tidak pernah minus.
"""
import pytest

from core_utils import now_iso

KSC = "ent_ksc"
REK = "rek_r16"


@pytest.fixture(scope="module")
async def siap(klien, kepala_admin, db):
    from services import amendment_service as ams
    await ams.ensure_reasons()
    await db.bank_accounts.insert_one({"id": REK, "name": "Bank R16", "entity_id": KSC, "account_type": "bank",
                                       "cash_type": "kas_besar", "is_active": True, "opening_balance": 0})
    return {}


async def _sup(db, sid):
    await db.suppliers.insert_one({"id": sid, "code": sid.upper(), "name": f"Pemasok {sid}", "entity_id": KSC,
                                   "status": "active", "advance_balance": 0.0, "payment_term_code": "NET30"})


async def _bill(db, bid, sup, total):
    await db.vendor_bills.insert_one({"id": bid, "bill_number": bid.upper(), "entity_id": KSC, "status": "posted",
                                      "supplier_id": sup, "supplier_name": f"Pemasok {sup}", "grand_total": total,
                                      "amount_paid": 0, "payments": [], "po_id": "", "bill_date": now_iso()[:10],
                                      "bill_type": "", "created_at": now_iso()})


async def _kasus(klien, h, sup, aksi, nominal):
    if aksi == "uang_muka_supplier":   # P1-F — uang muka hanya dari kelebihan bayar yang nyata
        from db import db as _db
        from pembantu_lebih_bayar import lebih_bayar
        await lebih_bayar(_db, sup, KSC, nominal)
    r = await klien.post("/api/finance-cases", headers=h, json={
        "case_type": "lebih_bayar_supplier", "amount": nominal, "supplier_id": sup, "entity_id": KSC,
        "source": {"kind": "manual", "label": f"uji {aksi}"}})
    assert r.status_code == 200, r.text
    case = r.json()
    isi = {"action": aksi, "reason_code": "supplier_advance", "supplier_id": sup, "amount": nominal}
    if aksi == "terima_refund_supplier":
        isi["account_id"] = REK
    r = await klien.post(f"/api/finance-cases/{case['id']}/resolve", headers=h, json=isi)
    return case, r


async def _sisa_buku(sup):
    from services import supplier_advance_service as sas
    return next((x for x in (await sas.subledger(KSC))["baris"] if x["supplier_id"] == sup), {}).get("sisa", 0)


async def test_G5B_R1_6_U1_refund_di_sela_potongan_kontrabon(klien, kepala_admin, db, siap, monkeypatch):
    """Probe P3 tinjauan: potongan kontrabon membaca versi & tersedia 500.000; di sela itu refund kasus 500.000 lolos;
    potongan lalu menang CAS → buku pembantu −500.000. Kini refund menaikkan versi → potongan 409."""
    from services import contra_bon_service as cbs
    from services import supplier_advance_service as sas
    await _sup(db, "sup_r16")
    case, r = await _kasus(klien, kepala_admin, "sup_r16", "uang_muka_supplier", 500_000)
    assert r.status_code == 200, r.text
    assert (await sas.uang_muka_tersedia(KSC, "sup_r16", "usaha"))["tersedia"] == 500_000
    await _bill(db, "vb_r16", "sup_r16", 600_000)
    cb = (await klien.post("/api/contra-bons", headers=kepala_admin, json={
        "supplier_id": "sup_r16", "entity_id": KSC, "bills": [{"bill_id": "vb_r16"}]})).json()
    asli = cbs.available_credits
    sela = {}

    async def bungkus(*a, **kw):
        hasil = await asli(*a, **kw)
        if kw.get("ledger") and "refund" not in sela:   # add_deduction sudah membaca versi kolam
            _, rr = await _kasus(klien, kepala_admin, "sup_r16", "terima_refund_supplier", 500_000)
            sela["refund"] = (rr.status_code, rr.text[:200])
        return hasil
    monkeypatch.setattr(cbs, "available_credits", bungkus)
    r = await klien.post(f"/api/contra-bons/{cb['id']}/deductions", headers=kepala_admin, json={
        "kind": "supplier_advance", "ref_id": case["id"], "amount": 500_000})
    monkeypatch.undo()
    assert sela["refund"][0] == 200, sela
    assert r.status_code == 409, r.text
    assert not [d for d in (await db.contra_bons.find_one({"id": cb["id"]}))["deductions"]
                if d.get("kind") == "supplier_advance"]
    assert (await sas.uang_muka_tersedia(KSC, "sup_r16", "usaha"))["tersedia"] == 0
    assert await _sisa_buku("sup_r16") == 0


async def test_G5B_R1_6_U2_potongan_di_sela_refund_refund_ditolak_tanpa_uang_bergerak(klien, kepala_admin, db, siap,
                                                                                    monkeypatch):
    """Sebaliknya: refund sudah memeriksa (versi & sisa dibaca), potongan bayar tagihan memakai uang muka di sela → refund
    409, niat dicabut, tanpa kas masuk."""
    from services import ap_payment_service as aps
    from services import finance_case_actions as fca
    from services import supplier_advance_service as sas
    from services.book_date import tanggal_buku   # G1-I (X1-08): bayar tidak mendahului uang muka (tanggal WIB)
    await _sup(db, "sup_r16b")
    _, r = await _kasus(klien, kepala_admin, "sup_r16b", "uang_muka_supplier", 500_000)
    assert r.status_code == 200, r.text
    await _bill(db, "vb_r16b", "sup_r16b", 500_000)
    asli = fca.precheck
    sela = {}

    async def bungkus(action, case, payload, **kw):
        rencana = await asli(action, case, payload, **kw)
        if action == "terima_refund_supplier" and "potong" not in sela:
            sela["potong"] = await aps.pay_payable(kind="vendor_bill", target_id="vb_r16b",
                                                   actor={"id": "u_r16", "name": "Uji R16"}, amount=0,
                                                   paid_at=tanggal_buku(), bank_account_id="",
                                                   idempotency_key="r16b-potong")
        return rencana
    monkeypatch.setattr(fca, "precheck", bungkus)
    case, r = await _kasus(klien, kepala_admin, "sup_r16b", "terima_refund_supplier", 500_000)
    monkeypatch.undo()
    assert sela["potong"]["potongan_uang_muka"]["status"] == "diterapkan", sela
    assert r.status_code == 409 and "Muat ulang" in r.text, r.text
    c = await db.finance_cases.find_one({"id": case["id"]}, {"_id": 0})
    assert not c.get("resolution_intent") and c["status"] != "resolved" and "saga_lock" not in c
    assert await db.cash_transactions.count_documents({"ref_type": "finance_case", "ref_id": case["id"]}) == 0
    assert (await sas.uang_muka_tersedia(KSC, "sup_r16b", "usaha"))["tersedia"] == 0
    assert await _sisa_buku("sup_r16b") == 0


async def test_G5B_R1_6_U3_refund_biasa_tetap_jalan_dan_menaikkan_versi(klien, kepala_admin, db, siap):
    from services import supplier_advance_service as sas
    await _sup(db, "sup_r16c")
    _, r = await _kasus(klien, kepala_admin, "sup_r16c", "uang_muka_supplier", 300_000)
    assert r.status_code == 200, r.text
    v = await sas.versi_kolam(KSC, "sup_r16c", "usaha")
    case, r = await _kasus(klien, kepala_admin, "sup_r16c", "terima_refund_supplier", 200_000)
    assert r.status_code == 200, r.text
    assert await sas.versi_kolam(KSC, "sup_r16c", "usaha") == v + 1
    assert (await sas.uang_muka_tersedia(KSC, "sup_r16c", "usaha"))["tersedia"] == 100_000
    assert await _sisa_buku("sup_r16c") == 100_000
