"""G5-A putaran perbaikan 1 — T1 Missing (tinjauan per tugas): uji peta dampak titipan per PT yang belum ditulis di T1.

  U6  F1 — kwitansi dari mutasi bank (`POST /bank-reconciliation/lines/{id}/receipt`) memakai titipan: hanya titipan PT
      baris mutasi. C bertitipan A 100.000 + B 30.000; mutasi B 50.000 + titipan 30.000 → pesanan B 80.000 lunas, titipan
      B 0, A tetap 100.000. Mutasi B kedua 50.000 + titipan 40.000 → 400 (titipan B 0; titipan A tidak terpakai).
  U7  D2 — "Terima + kelebihan jadi titipan" atas laporan di PT B: pesanan B 100.000, laporan 150.000 → kelebihan 50.000
      menjadi titipan PT B (bukan PT pemilik data A).
  U9  Keputusan selisih "alokasikan" atas kwitansi PT B yang lebih bayar 20.000 → titipan B 20.000 → 0 (pesanan B lain
      +20.000); titipan A tetap. Keputusan "kembalikan" di PT B: titipan B berkurang, kas keluar di PT B.
  U12 Kartu kwitansi asisten (`ai_cards._prep_receipt`) membaca titipan PT sesi (`/ar-receipts/deposit` tanpa PT di
      isian → PT sesi); mode Semua PT ditolak `prepare` sebelum kartu disusun (`MSG_SEMUA_PT`, tanpa panggilan API —
      diuji langsung sejak R2), jadi tidak pernah menulis 0 palsu.

Persiapan: PT A = `ent_ksc` (pemilik data pelanggan), PT B = `ent_kanda`; rekening transfer di kedua PT (ALUR API);
pesanan = FIXTURE dokumen (+ jurnal pendapatan lewat `gl_service.post_sales_order` untuk pesanan terkirim).

    python -m pytest backend/tests_mem/test_G5A_R1_T1_peta_dampak.py -n 0 -q -p no:cacheprovider
"""
from __future__ import annotations

import itertools
import uuid

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio

A, B = "ent_ksc", "ent_kanda"
PDF = b"%PDF-1.4\n" + b"0" * 2048
_n = itertools.count(1)
SIMPAN: dict = {}


@pytest.fixture(scope="module", autouse=True)
def _unggahan_sementara(tmp_path_factory):
    from services import storage_service
    mp = pytest.MonkeyPatch()
    mp.setattr(storage_service, "STORAGE_DIR", tmp_path_factory.mktemp("unggahan_g5r1"))
    yield
    mp.undo()


def _id(awal: str) -> str:
    return f"{awal}_g5r1p_{uuid.uuid4().hex[:8]}"


async def _rekening(klien, h, eid: str, nomor: str) -> str:
    r = await klien.post("/api/bank-accounts", headers=h, json={
        "account_type": "bank", "bank_name": "BCA", "purposes": ["penerimaan_pelanggan"],
        "payment_method_codes": ["transfer"], "default_receiving_methods": ["transfer"], "name": f"BCA {nomor}",
        "account_number": nomor, "holder_name": "PT Uji", "entity_id": eid})
    assert r.status_code == 200, r.text
    return r.json()["id"]


@pytest.fixture(scope="module")
async def siap(klien, db, sesi):
    from services import amendment_service
    await amendment_service.ensure_reasons()
    hA = await sesi("admin@kainnusantara.id", entitas=A)
    hB = await sesi("admin@kainnusantara.id", entitas=B)
    TA = await _rekening(klien, hA, A, "562-000-0001")
    TB = await _rekening(klien, hB, B, "562-000-0002")
    C = _id("cus")
    await db.customers.insert_one({"id": C, "name": "Toko G5R1P C", "entity_id": A, "status": "active"})   # FIXTURE
    return {"hA": hA, "hB": hB, "TA": TA, "TB": TB, "C": C}


async def _pesanan(db, cid, eid, total, *, status="shipped", **lain) -> dict:
    from services import gl_service as gl
    so = {"id": _id("so"), "number": f"SO-G5R1P-{next(_n)}", "entity_id": eid, "customer_id": cid,
          "customer_name": "Toko G5R1P C", "status": status, "grand_total": float(total), "ppn_amount": 0.0,
          "payments": [], "paid_total": 0, "payment_status": "unpaid", "payment_term_code": "NET30", "items": [],
          "created_at": now_iso(), "payment_method_code": "", "receiving_account_id": "", "receiving_account": {},
          **lain}
    await db.sales_orders.insert_one(dict(so))                                                         # FIXTURE
    if status == "shipped":
        assert await gl.post_sales_order(so)
    return so


async def _kw(klien, h, cid, eid, amount, **lain):
    r = await klien.post("/api/ar-receipts", headers=h, json={
        "customer_id": cid, "amount": amount, "method": "transfer", "entity_id": eid,
        "reference_no": f"TRF-G5R1P-{next(_n)}", **lain})
    return r


async def _titipan(db, cid):
    from services import customer_deposit_service as cds
    c = await db.customers.find_one({"id": cid}, {"_id": 0})
    return cds.saldo_dari(c, A), cds.saldo_dari(c, B)


async def _mutasi(db, rek: str, eid: str, nominal: float) -> dict:
    from services import bank_recon_service as brs
    res = await brs.import_lines(rek, eid, [{"stmt_date": now_iso()[:10], "amount": nominal, "direction": "in",
                                            "description": f"TRF TOKO G5R1P {next(_n)}", "ref": "",
                                            "external_id": _id("ext")}], "uji G5-A R1")
    assert res["imported"] == 1, res
    return await db.bank_statement_lines.find_one({"import_batch": res["import_batch"]}, {"_id": 0})


async def test_G5A_R1_T1_U6_F1_kwitansi_dari_mutasi_hanya_titipan_PT_mutasi(klien, db, siap):
    C = siap["C"]
    assert (await _kw(klien, siap["hA"], C, A, 100_000, jadikan_titipan=True)).status_code == 200
    assert (await _kw(klien, siap["hB"], C, B, 30_000, jadikan_titipan=True)).status_code == 200
    assert await _titipan(db, C) == (100_000, 30_000)
    so = await _pesanan(db, C, B, 80_000)
    ln = await _mutasi(db, siap["TB"], B, 50_000)
    r = await klien.post(f"/api/bank-reconciliation/lines/{ln['id']}/receipt", headers=siap["hB"], json={
        "customer_id": C, "amount": 50_000, "method": "transfer", "use_deposit_amount": 30_000,
        "allocations": [{"order_id": so["id"], "amount": 80_000}], "reference_no": f"TRF-M-{next(_n)}"})
    assert r.status_code == 200, r.text
    assert r.json()["receipt"]["entity_id"] == B
    assert await _titipan(db, C) == (100_000, 0)
    so2 = await _pesanan(db, C, B, 90_000)
    ln2 = await _mutasi(db, siap["TB"], B, 50_000)
    r = await klien.post(f"/api/bank-reconciliation/lines/{ln2['id']}/receipt", headers=siap["hB"], json={
        "customer_id": C, "amount": 50_000, "method": "transfer", "use_deposit_amount": 40_000,
        "allocations": [{"order_id": so2["id"], "amount": 90_000}], "reference_no": f"TRF-M-{next(_n)}"})
    assert r.status_code == 400, r.text
    assert "Titipan pelanggan di PT ini" in r.json()["detail"]
    assert await _titipan(db, C) == (100_000, 0)


async def test_G5A_R1_T1_U7_D2_kelebihan_lapor_bayar_jadi_titipan_PT_laporan(klien, db, siap):
    C = siap["C"]
    so = await _pesanan(db, C, B, 100_000, status="approved", payment_term_code="CBD",
                        pay_hold={"since": now_iso(), "due_at": "", "required": 100_000.0, "basis": "tercatat"})
    r = await klien.post(f"/api/sales-orders/{so['id']}/payment-reports", headers=siap["hB"], json={
        "amount": 150_000, "transfer_date": now_iso()[:10], "account_id": siap["TB"], "method": "transfer",
        "reference_no": f"TRF-D2-{next(_n)}", "lebih_sisa_dikonfirmasi": True})
    assert r.status_code == 200, r.text
    rep = r.json()
    r = await klien.post(f"/api/payment-reports/{rep['id']}/attachments", headers=siap["hB"],
                         files={"file": ("bukti.pdf", PDF, "application/pdf")})
    assert r.status_code == 200, r.text
    sebelum = await _titipan(db, C)
    r = await klien.post(f"/api/payment-reports/{rep['id']}/terima", headers=siap["hB"], json={"kelebihan_titipan": True})
    assert r.status_code == 200, r.text
    assert r.json()["lebih_bayar_titipan"] == 50_000
    assert await _titipan(db, C) == (sebelum[0], round(sebelum[1] + 50_000, 2))


async def test_G5A_R1_T1_U9_keputusan_selisih_memakai_titipan_PT_keputusan(klien, db, siap):
    C = siap["C"]
    a0, b0 = await _titipan(db, C)
    so1 = await _pesanan(db, C, B, 80_000)
    so2 = await _pesanan(db, C, B, 60_000)
    r = await _kw(klien, siap["hB"], C, B, 100_000, allocations=[{"order_id": so1["id"], "amount": 80_000}],
                  variance={"kind": "allocate", "reason_code": "customer_overtransfer", "note": "uji U9",
                            "allocations": [{"order_id": so2["id"], "amount": 20_000}]})
    assert r.status_code == 200, r.text
    assert r.json().get("variance_decision"), r.json().get("variance")
    o2 = await db.sales_orders.find_one({"id": so2["id"]}, {"_id": 0})
    assert round(sum(float(p.get("amount") or 0) for p in o2.get("payments") or []), 2) == 20_000
    assert await _titipan(db, C) == (a0, b0)                       # +20.000 kelebihan lalu −20.000 dialokasikan, di B
    so3 = await _pesanan(db, C, B, 50_000)
    r = await _kw(klien, siap["hB"], C, B, 65_000, allocations=[{"order_id": so3["id"], "amount": 50_000}],
                  variance={"kind": "refund", "reason_code": "customer_overtransfer", "note": "uji U9 kembalikan",
                            "method": "transfer", "account_id": siap["TB"]})
    assert r.status_code == 200, r.text
    kas = await db.cash_transactions.find_one({"ref_type": "ar_refund", "direction": "out", "amount": 15_000},
                                              {"_id": 0})
    assert kas and kas["entity_id"] == B
    assert await _titipan(db, C) == (a0, b0)                       # kelebihan 15.000 masuk lalu dikembalikan, di B


async def test_G5A_R1_T1_U12_kartu_asisten_titipan_PT_sesi(db, siap):
    from services import ai_cards

    class Api:
        def __init__(self, ent):
            self.ent = ent

        async def call(self, method, path, params=None, json=None):   # noqa: A002
            if path == "/api/ar-receipts/open-orders":
                return [{"order_id": "so_x", "number": "SO-X", "outstanding": 500_000}]
            if path == "/api/ar-receipts/deposit":
                from services import customer_deposit_service as cds
                return {"entity_id": self.ent, "deposit_balance": await cds.saldo(params["customer_id"], self.ent)}
            return {"items": []}

    a, b = await _titipan(db, siap["C"])
    for ent, harap in ((A, a), (B, b)):
        out = await ai_cards._prep_receipt(Api(ent), {"customer_id": siap["C"], "amount": 600_000,   # noqa: SLF001
                                                      "allocations": [{"order_id": "so_x", "amount": 500_000}]})
        baris = next(x for x in out["plan"]["rows"] if x["label"].startswith("Titipan pelanggan"))
        assert (baris["before"], baris["after"]) == (harap, round(harap + 100_000, 2)), baris
    # G5-A R2 (tinjauan ulang) — penolakan Semua PT benar-benar diuji: `prepare` menolak SEBELUM kartu disusun, jadi tidak
    # ada panggilan `/api/ar-receipts/deposit` (yang di Semua PT menjawab `deposit_balance: null`) dan tidak ada 0 palsu.
    from types import SimpleNamespace

    from fastapi import HTTPException

    class ApiTercatat(Api):
        panggilan: list = []

        async def call(self, method, path, params=None, json=None):   # noqa: A002
            self.panggilan.append(path)
            return await super().call(method, path, params=params, json=json)
    api = ApiTercatat("all")
    for ctx in (SimpleNamespace(view_all=True, active_entity_id=A), SimpleNamespace(view_all=False, active_entity_id="all")):
        with pytest.raises(HTTPException) as e:
            await ai_cards.prepare("ar_receipt_create", {"customer_id": siap["C"], "amount": 600_000}, api=api,
                                   user={"id": "u_uji", "name": "Uji"}, ctx=ctx)
        assert (e.value.status_code, e.value.detail) == (400, ai_cards.MSG_SEMUA_PT)
    assert api.panggilan == []
