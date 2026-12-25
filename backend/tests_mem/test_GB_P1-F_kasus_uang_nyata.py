"""P1-F — kasus keuangan harus menunjuk uang yang nyata: uang muka pemasok hanya dari kelebihan bayar tagihan yang belum dipakai,
dan kasus salah PT hanya dari titipan dana di rekening PT penerima."""
from __future__ import annotations

import pytest

from pembantu_g7t3 import dunia_uang, jalan, ku, mati_tiap_titik, serempak  # noqa: F401
from test_GB_G7T_titik_mati import mesin  # noqa: F401

pytestmark = pytest.mark.anyio
KSC = ku.KSC


async def _pemasok(db):
    s = ku.uid("sup")
    await db.suppliers.insert_one({"id": s, "code": s[-8:].upper(), "name": "Pemasok " + s[-5:], "entity_id": KSC, "status": "active",
                                   "advance_balance": 0.0, "payment_term_code": "NET30", "created_at": ku.kini()})
    return s


async def _kasus(klien, h, s, nominal, sumber=None):
    r = await klien.post("/api/finance-cases", headers={**h, "X-Entity-Id": KSC}, json={
        "case_type": "lebih_bayar_supplier", "amount": nominal, "supplier_id": s, "entity_id": KSC,
        "source": sumber or {"kind": "manual", "label": ku.uid("uji")}})
    assert r.status_code == 200, r.text
    return r.json()["id"]


async def _selesai(klien, h, i, s, nominal):
    return await klien.post(f"/api/finance-cases/{i}/resolve", headers={**h, "X-Entity-Id": KSC}, json={
        "action": "uang_muka_supplier", "reason_code": "supplier_advance", "supplier_id": s, "amount": nominal})


async def _uang_muka(db, s):
    return (await db.suppliers.find_one({"id": s})).get("advance_balance")


async def test_tanpa_kelebihan_bayar_ditolak(klien, kepala_admin, db, dunia_uang):  # noqa: F811
    s = await _pemasok(db)
    i = await _kasus(klien, kepala_admin, s, 900_000)
    r = await _selesai(klien, kepala_admin, i, s, 900_000)
    assert r.status_code == 400 and "Tidak ada kelebihan bayar" in r.text and "Uang Muka Pemasok" in r.text, r.text
    assert await _uang_muka(db, s) == 0
    d = await db.finance_cases.find_one({"id": i})
    assert d["status"] != "resolved" and not d.get("resolution_intent") and "saga_lock" not in d


async def test_kelebihan_yang_sama_hanya_sekali(klien, kepala_admin, db, dunia_uang):  # noqa: F811
    s = await _pemasok(db)
    b = ku.lebih_bayar(serempak(db), s, nominal=200_000)
    a, c = await _kasus(klien, kepala_admin, s, 150_000), await _kasus(klien, kepala_admin, s, 100_000)
    r = await _selesai(klien, kepala_admin, a, s, 150_000)
    assert r.status_code == 200 and any(x["id"] == b for x in r.json()["documents"]), r.text
    r = await _selesai(klien, kepala_admin, c, s, 100_000)
    assert r.status_code == 400 and "50.000" in r.text, r.text
    assert (await _selesai(klien, kepala_admin, c, s, 50_000)).status_code == 200
    assert await _uang_muka(db, s) == 200_000


async def test_tagihan_yang_ditunjuk_membatasi(klien, kepala_admin, db, dunia_uang):  # noqa: F811
    s = await _pemasok(db)
    b = ku.lebih_bayar(serempak(db), s, nominal=30_000)
    ku.lebih_bayar(serempak(db), s, nominal=500_000)
    i = await _kasus(klien, kepala_admin, s, 100_000, {"kind": "vendor_bill", "id": b, "label": b})
    assert (await _selesai(klien, kepala_admin, i, s, 100_000)).status_code == 400
    assert (await _selesai(klien, kepala_admin, i, s, 30_000)).status_code == 200


async def test_kasus_lama_tanpa_tunjukan_ikut_mengurangi(klien, kepala_admin, db, dunia_uang):  # noqa: F811
    s = await _pemasok(db)
    ku.lebih_bayar(serempak(db), s, nominal=200_000)
    await db.finance_cases.insert_one({"id": ku.uid("fcs"), "entity_id": KSC, "supplier_id": s, "case_type": "lebih_bayar_supplier", "status": "resolved",
                                       "resolution": {"action": "uang_muka_supplier", "amount": 180_000},
                                       "resolution_intent": {"action": "uang_muka_supplier", "op_id": "x_1", "status": "done", "steps": {}}})
    i = await _kasus(klien, kepala_admin, s, 100_000)
    r = await _selesai(klien, kepala_admin, i, s, 100_000)
    assert r.status_code == 400 and "20.000" in r.text, r.text


async def test_dua_kasus_bersamaan_satu_yang_kalah(klien, kepala_admin, db, dunia_uang, monkeypatch):  # noqa: F811
    """Keduanya lolos pemeriksaan; yang menandai kelebihannya belakangan ditolak dan niatnya dicabut."""
    from services import finance_case_actions as fca
    s = await _pemasok(db)
    b = ku.lebih_bayar(serempak(db), s, nominal=200_000)
    a, c = await _kasus(klien, kepala_admin, s, 200_000), await _kasus(klien, kepala_admin, s, 200_000)
    asli, hasil = fca._tandai_kelebihan, {}

    async def sela(case, *x):
        if case["id"] == a and not hasil:
            hasil["lain"] = 1
            hasil["lain"] = await _selesai(klien, kepala_admin, c, s, 200_000)
        return await asli(case, *x)
    monkeypatch.setattr(fca, "_tandai_kelebihan", sela)
    r = await _selesai(klien, kepala_admin, a, s, 200_000)
    assert hasil["lain"].status_code == 200, hasil["lain"].text
    assert r.status_code == 409 and "Tidak ada kelebihan bayar" in r.text, r.text
    assert await _uang_muka(db, s) == 200_000
    d = await db.finance_cases.find_one({"id": a})
    assert not d.get("resolution_intent") and "saga_lock" not in d and d["status"] != "resolved"
    assert len((await db.vendor_bills.find_one({"id": b}))["kelebihan_dipakai"]) == 1


async def test_mati_di_tiap_tulisan(klien, kepala_admin, db, dunia_uang, mesin, monkeypatch):  # noqa: F811
    await mati_tiap_titik("kasus_selesai", klien, kepala_admin, db, dunia_uang, mesin, monkeypatch)


async def test_salah_pt_tanpa_titipan_dana_ditolak(klien, kepala_admin, db, dunia_uang):  # noqa: F811
    from services import finance_case_actions as fca, interco_money_service as money
    cus, so = ku._toko(serempak(db)), ku.uid("so")
    await db.sales_orders.insert_one({"id": so, "number": so.upper(), "entity_id": "ent_kanda", "customer_id": cus, "grand_total": 200_000, "status": "confirmed",
                                      "payments": [], "paid_total": 0.0, "created_at": ku.kini()})
    asli = money.assert_pair
    money.assert_pair = _boleh
    try:
        with pytest.raises(fca.CaseActionError, match="belum menunjuk uang masuknya"):
            await fca._cek_settlement_antar_entitas({"id": "k", "entity_id": KSC, "customer_id": cus, "source": {"kind": "manual"}},
                                                    {"owner_entity_id": "ent_kanda", "order_id": so, "amount": 200_000})
    finally:
        money.assert_pair = asli


async def _boleh(*_a, **_k):
    return None
