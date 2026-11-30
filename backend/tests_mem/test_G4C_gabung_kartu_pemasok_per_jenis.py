"""G4-C susulan gabung (M25/T8 × G4-A kartu pihak Bagian 1) — kartu pemasok per JENIS hutang yang terlihat pelaku.

`/suppliers/{id}/360` (kepala `payables`, `finance`, `vendor_bills`, `documents`, `counts`) dan daftar berhalaman
`/suppliers/{id}/card/{tagihan|pembayaran|kontrabon}` (`services/supplier_card_lists.py`) disaring
`vendor_kind.jenis_terlihat` + `saring_tagihan` (tagihan, pembayaran) dan `ap_ledger` (kontrabon):
* pemegang `vendor_bill.view` saja tidak melihat tagihan/pembayaran/kontrabon Hutang Biaya;
* pemegang `expense_bill.view` saja melihat tagihan biaya — juga di kartu pemasok NON-PRODUK (satu kartu pemasok);
* kartu pemasok non-produk tanpa `vendor_biaya.view` = 404 (sama dengan `/360`, VB-1).

Fixture (disisipkan langsung), PT `ent_ksc`, hitungan tangan:
  Pemasok produk P: tagihan usaha U 300.000 posted (2 bayar, 1 batal) + tagihan biaya B (`ap_ledger` biaya, kampanye)
  200.000 posted (1 bayar) · kontrabon usaha + kontrabon biaya.
  Pemasok non-produk V: tagihan biaya E 150.000 posted (1 bayar) · kontrabon biaya.
  usaha saja di P: tagihan 1 (U), pembayaran 2 (3 − 1 batal), kontrabon 1, sisa 300.000 · biaya saja di P: tagihan 1
  (B), pembayaran 1, kontrabon 1, sisa 200.000 · dua izin di P: 2 / 3 / 2, sisa 500.000 · biaya saja di V: 1 / 1 / 1,
  sisa 150.000.
"""
from __future__ import annotations

import uuid

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"
S: dict = {}


def _id(awal: str) -> str:
    return f"{awal}_g4cg_{uuid.uuid4().hex[:8]}"


def _tagihan(sup, total, bayar, **lain):
    return {"id": _id("vb"), "bill_number": f"VB-G{uuid.uuid4().hex[:6].upper()}", "entity_id": KSC,
            "supplier_id": sup, "supplier_name": "Pemasok G4C", "status": "posted", "grand_total": float(total),
            "subtotal": float(total), "amount_paid": float(sum(p["amount"] for p in bayar if not p.get("voided"))),
            "payments": bayar, "items": [], "timeline": [], "bill_date": "2026-11-01", "due_date": "2026-12-31",
            "created_at": now_iso(), **lain}


def _bayar(n, voided=()):
    return [{"id": _id("pay"), "amount": 10_000.0, "method": "transfer", "paid_at": f"2026-11-{i + 2:02d}",
             **({"voided": True} if i in voided else {})} for i in range(n)]


def _kontrabon(sup, bill, ledger=""):
    return {"id": _id("cbn"), "number": f"CB-G{uuid.uuid4().hex[:5]}", "entity_id": KSC, "supplier_id": sup,
            "status": "approved", "created_at": now_iso(), "timeline": [], "payments": [], "decisions": [],
            "deductions": [], **({"ap_ledger": ledger} if ledger else {}),
            "bills": [{"bill_id": bill["id"], "bill_number": bill["bill_number"], "applied_amount": 10_000.0,
                       "settled_amount": 0.0, "po_id": None}]}


@pytest.fixture(scope="module")
async def data(db, akun, sesi, peran_tanpa_acuan):
    if S:
        return S
    p, v = _id("sup"), _id("sup")
    await db.suppliers.insert_one({"id": p, "name": "Produk G4C", "code": p[-6:].upper(), "entity_id": KSC,
                                   "status": "active"})
    await db.suppliers.insert_one({"id": v, "name": "Jasa G4C", "code": v[-6:].upper(), "entity_id": "all",
                                   "status": "active", "vendor_kind": "non_produk"})
    u = _tagihan(p, 320_000, _bayar(3, voided=(1,)))            # sisa 320.000 − 20.000 = 300.000
    b = _tagihan(p, 210_000, _bayar(1), ap_ledger="biaya")       # kampanye ber-Hutang Biaya, sisa 200.000
    e = _tagihan(v, 160_000, _bayar(1), bill_type="expense", ap_ledger="biaya")   # sisa 150.000
    await db.vendor_bills.insert_many([dict(x) for x in (u, b, e)])
    cu, cb, ce = _kontrabon(p, u), _kontrabon(p, b, "biaya"), _kontrabon(v, e, "biaya")
    await db.contra_bons.insert_many([dict(x) for x in (cu, cb, ce)])
    dasar = {"supplier": ["view"], "contra_bon": ["view"]}
    S.update({
        "P": p, "V": v, "U": u, "B": b, "E": e, "CU": cu, "CB": cb, "CE": ce,
        "usaha": await sesi(await akun(await peran_tanpa_acuan({**dasar, "vendor_bill": ["view"]}, label="G4Cg usaha"))),
        "biaya": await sesi(await akun(await peran_tanpa_acuan(
            {**dasar, "expense_bill": ["view"], "vendor_biaya": ["view"]}, label="G4Cg biaya"))),
        "dua": await sesi(await akun(await peran_tanpa_acuan(
            {**dasar, "vendor_bill": ["view"], "expense_bill": ["view"], "vendor_biaya": ["view"]}, label="G4Cg dua"))),
    })
    return S


async def _kartu(klien, h, sid):
    r = await klien.get(f"/api/suppliers/{sid}/360", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


async def _daftar(klien, h, sid, daftar):
    r = await klien.get(f"/api/suppliers/{sid}/card/{daftar}", headers=h)
    assert r.status_code == 200, (daftar, r.text)
    return r.json()


async def test_G4C_gabung_360_kepala_dan_hitungan_per_jenis(klien, data):
    for siapa, sid, hit, sisa, tagihan in (
            ("usaha", data["P"], (1, 2, 1), 300_000, {data["U"]["id"]}),
            ("biaya", data["P"], (1, 1, 1), 200_000, {data["B"]["id"]}),
            ("dua", data["P"], (2, 3, 2), 500_000, {data["U"]["id"], data["B"]["id"]}),
            ("biaya", data["V"], (1, 1, 1), 150_000, {data["E"]["id"]})):
        j = await _kartu(klien, data[siapa], sid)
        c = j["counts"]
        assert (c["tagihan"], c["pembayaran"], c["kontrabon"]) == hit, (siapa, c)
        assert j["payables"]["outstanding"] == sisa, (siapa, j["payables"])
        assert j["finance"]["ap_outstanding"] == sisa, (siapa, j["finance"])
        assert {b["id"] for b in j["vendor_bills"]} == tagihan, siapa
        assert {d["source_id"] for d in j["documents"] if d["doc_type"] == "vendor_bill"} == tagihan, siapa
        assert {"ringkasan", "tagihan", "pembayaran"} <= set(j["sections_allowed"]), (siapa, j["sections_allowed"])


async def test_G4C_gabung_daftar_kartu_per_jenis(klien, data):
    for siapa, sid, tagihan, n_bayar, kontrabon in (
            ("usaha", data["P"], {data["U"]["id"]}, 2, {data["CU"]["id"]}),
            ("biaya", data["P"], {data["B"]["id"]}, 1, {data["CB"]["id"]}),
            ("dua", data["P"], {data["U"]["id"], data["B"]["id"]}, 3, {data["CU"]["id"], data["CB"]["id"]}),
            ("biaya", data["V"], {data["E"]["id"]}, 1, {data["CE"]["id"]})):
        t = await _daftar(klien, data[siapa], sid, "tagihan")
        assert {r["id"] for r in t["items"]} == tagihan and t["total"] == len(tagihan), (siapa, t)
        p = await _daftar(klien, data[siapa], sid, "pembayaran")
        assert {r["bill_id"] for r in p["items"]} == tagihan and p["total"] == n_bayar, (siapa, p)
        k = await _daftar(klien, data[siapa], sid, "kontrabon")
        assert {r["id"] for r in k["items"]} == kontrabon and k["total"] == len(kontrabon), (siapa, k)


async def test_G4C_gabung_kartu_non_produk_tanpa_izin_vendor_biaya_404(klien, data):
    assert (await klien.get(f"/api/suppliers/{data['V']}/360", headers=data["usaha"])).status_code == 404
    for daftar in ("tagihan", "pembayaran", "kontrabon"):
        r = await klien.get(f"/api/suppliers/{data['V']}/card/{daftar}", headers=data["usaha"])
        assert r.status_code == 404, (daftar, r.status_code, r.text)
