"""G5-A putaran perbaikan 2 — DUA EMBER TITIPAN TERLACAK per PT (keputusan lead; probe Q1a, Q1b, Q2, Q3).

R1 menghitung "menunggu kepastian" ulang dari kwitansi ber-`unapplied_amount` dengan aturan HARI INI. Akibatnya:
  Q1a  kunci hantu sesudah PT pindah dasar `tercatat` → `terverifikasi`: kwitansi transfer lama yang kelebihannya SUDAH
       terpakai dinilai ulang "belum cocok mutasi" dan mengunci titipan baru yang sah (80.000 tertahan).
  Q1b  data lama: kelebihan giro yang sudah terpakai sebelum pembaruan tetap dihitung menunggu → titipan baru terkunci.
  Q2   uang muka pesanan dari tunai yang belum disetor, dipindah ke titipan (pesanan batal), langsung SIAP → membuka tahan
       CBD pesanan lain.
  Q3   cek siap → pakai bukan satu tulisan: dua kwitansi bersamaan masing-masing memakai 100.000 dari "siap 100.000 +
       menunggu 100.000 (giro)" → giro belum cair ikut terpakai.

Kini (`customer_deposit_service`): ember MENUNGGU = entri per kwitansi asal `titipan_menunggu.{PT}.{kwitansi}` yang ditulis
saat uangnya masuk (kepastian dinilai SAAT ITU), SIAP = jumlah PT − Σ menunggu efektif; pemakaian dibatasi siap di tulisan
bersyarat `titipan_rev` yang sama; peristiwa kepastian (cocok mutasi, setoran diterima) melepas entri, lepas tautan
mengunci ulang sebesar yang masih ada.

Hitung tangan (PT `ent_ksc`):
  U1 (Q1a) dasar `tercatat`: titipan transfer 100.000 dipakai habis. Dasar → `terverifikasi`: titipan transfer 80.000 →
     siap 0 / menunggu 80.000. Mutasi 80.000 dicocokkan ke kasnya → siap 80.000 / menunggu 0; pakai 50.000 → 200 (siap
     30.000). Tautan dilepas → kunci ulang min(80.000 dilepas, siap 30.000) = 30.000 → siap 0 / menunggu 30.000; kwitansi
     mencatat kurang 50.000 (sudah terpakai).
  U2 (Q1b) data lama: kwitansi giro belum cair yang kelebihannya 100.000 sudah terpakai (titipan 0, tanpa entri) →
     titipan transfer baru 80.000 → siap 80.000 / menunggu 0.
  U3 (Q2) uang muka tunai sales 100.000 (belum disetor) di pesanan CBD A; A batal → titipan 100.000 = menunggu (tunai belum
     disetor, kwitansi asal); pakai untuk pesanan B → 400; setoran diterima → siap 100.000; pakai → 200, B tidak tertahan.
  U4 (Q3) siap 100.000 + menunggu 100.000 (giro); dua kwitansi bersamaan @100.000 → satu 200, satu 409; menunggu tetap
     100.000.

    python -m pytest backend/tests_mem/test_G5A_R2_dua_ember.py -n 0 -q -p no:cacheprovider
"""
from __future__ import annotations

import asyncio
import itertools
import uuid

import pytest

from core_utils import now_iso
from test_G5A_R3_lantai import invarian   # G5-A R3 (I-1) — titipan PT ≥ 0, Σ menunggu efektif ≤ titipan PT

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"
_n = itertools.count(1)


def _id(awal: str) -> str:
    return f"{awal}_g5r2_{uuid.uuid4().hex[:8]}"


async def _setel(klien, h, key, value):
    r = await klien.put("/api/config/values", headers=h, json={"items": [{
        "key": key, "value": value, "scope_type": "entity", "scope_id": KSC, "reason": "uji G5-A R2"}]})
    assert r.status_code == 200, r.text


@pytest.fixture(scope="module")
async def siap(klien, db, kepala_admin, akun, sesi):
    r = await klien.post("/api/bank-accounts", headers=kepala_admin, json={
        "account_type": "bank", "bank_name": "BCA", "purposes": ["penerimaan_pelanggan"],
        "payment_method_codes": ["transfer", "giro"], "default_receiving_methods": ["transfer"], "name": "BCA G5R2",
        "account_number": "567-000-0001", "holder_name": "PT Kain Suka Cita", "entity_id": KSC})
    assert r.status_code == 200, r.text
    T = r.json()["id"]
    r = await klien.post("/api/bank-accounts", headers=kepala_admin, json={
        "account_type": "cash", "bank_name": "", "purposes": ["penerimaan_pelanggan"], "payment_method_codes": ["cash"],
        "default_receiving_methods": ["cash"], "name": "Kas G5R2", "account_number": "567-K", "holder_name": "PT",
        "entity_id": KSC})
    assert r.status_code == 200, r.text
    await _setel(klien, kepala_admin, "pembayaran.sales_terima_tunai", "titipan")
    fin, sls = await akun("finance"), await akun("sales")
    return {"h": kepala_admin, "T": T, "K": r.json()["id"], "fin": fin, "sls": sls, "h_fin": await sesi(fin),
            "h_sls": await sesi(sls)}


async def _pelanggan(db, siap) -> str:
    P = _id("cus")
    await db.customers.insert_one({"id": P, "name": f"Toko G5R2 {P[-4:]}", "entity_id": KSC, "status": "active",
                                   "assigned_sales_id": siap["sls"]["id"]})                            # FIXTURE
    return P


async def _pesanan(db, cid, total, *, status="shipped", term="NET30") -> dict:
    from services import gl_service as gl
    so = {"id": _id("so"), "number": f"SO-G5R2-{next(_n)}", "entity_id": KSC, "customer_id": cid,
          "customer_name": "Toko", "status": status, "grand_total": float(total), "ppn_amount": 0.0, "payments": [],
          "paid_total": 0, "payment_status": "unpaid", "payment_term_code": term, "items": [],
          "created_at": now_iso(), "payment_method_code": "", "receiving_account_id": "", "receiving_account": {}}
    await db.sales_orders.insert_one(dict(so))                                                         # FIXTURE
    if status == "shipped":
        assert await gl.post_sales_order(so)
    return so


def _kw(P, amount, method="transfer", **lain):
    return {"customer_id": P, "amount": amount, "method": method, "entity_id": KSC,
            "reference_no": f"TRF-G5R2-{next(_n)}", **lain}


async def _rinci(P):
    from services import customer_deposit_service as cds
    r = await cds.rincian(P, KSC)
    return r["saldo"], r["siap"], r["menunggu"]


async def _mutasi(db, siap, nominal: float) -> dict:
    from services import bank_recon_service as brs
    res = await brs.import_lines(siap["T"], KSC, [{"stmt_date": now_iso()[:10], "amount": nominal, "direction": "in",
                                                  "description": f"TRF G5R2 {next(_n)}", "ref": "",
                                                  "external_id": _id("ext")}], "uji G5-A R2")
    assert res["imported"] == 1, res
    return await db.bank_statement_lines.find_one({"import_batch": res["import_batch"]}, {"_id": 0})


async def test_G5A_R2_U1_tanpa_kunci_hantu_sesudah_ganti_dasar_bayar(klien, db, siap):
    P = await _pelanggan(db, siap)
    r = await klien.post("/api/ar-receipts", headers=siap["h_fin"], json=_kw(P, 100_000, jadikan_titipan=True,
                                                                             account_id=siap["T"]))
    assert r.status_code == 200, r.text
    so = await _pesanan(db, P, 100_000)
    r = await klien.post("/api/ar-receipts", headers=siap["h_fin"], json=_kw(
        P, 0, use_deposit_amount=100_000, allocations=[{"order_id": so["id"], "amount": 100_000}]))
    assert r.status_code == 200, r.text
    await _setel(klien, siap["h"], "finance.tahan_kirim_dasar_bayar", "terverifikasi")
    try:
        r = await klien.post("/api/ar-receipts", headers=siap["h_fin"], json=_kw(P, 80_000, jadikan_titipan=True,
                                                                                 account_id=siap["T"]))
        assert r.status_code == 200, r.text
        rc = r.json()
        assert await _rinci(P) == (80_000, 0, 80_000)
        await invarian(db, P)
        ln = await _mutasi(db, siap, 80_000)
        r = await klien.post(f"/api/bank-reconciliation/lines/{ln['id']}/match", headers=siap["h_fin"],
                             json={"txn_id": rc["cash_txn_id"]})
        assert r.status_code == 200, r.text
        assert await _rinci(P) == (80_000, 80_000, 0)                     # dulu: menunggu 80.000 (kunci hantu)
        await invarian(db, P)
        so2 = await _pesanan(db, P, 50_000)
        r = await klien.post("/api/ar-receipts", headers=siap["h_fin"], json=_kw(
            P, 0, use_deposit_amount=50_000, allocations=[{"order_id": so2["id"], "amount": 50_000}]))
        assert r.status_code == 200, r.text
        r = await klien.post(f"/api/bank-reconciliation/lines/{ln['id']}/unmatch", headers=siap["h_fin"])
        assert r.status_code == 200, r.text
        assert await _rinci(P) == (30_000, 0, 30_000)                     # dikunci ulang sebesar yang masih ada
        await invarian(db, P)
        doc = await db.ar_receipts.find_one({"id": rc["id"]}, {"_id": 0})
        assert doc["titipan_kunci_ulang"]["kurang"] == 50_000
    finally:
        await _setel(klien, siap["h"], "finance.tahan_kirim_dasar_bayar", "tercatat")


async def test_G5A_R2_U2_data_lama_giro_terpakai_tidak_mengunci_titipan_baru(klien, db, siap):
    P = await _pelanggan(db, siap)
    await db.ar_receipts.insert_one({                                                                  # FIXTURE lama
        "id": _id("arc"), "number": "KSC/AR-LAMA-G5R2", "customer_id": P, "entity_id": KSC, "status": "posted",
        "method": "giro", "payment_method_code": "giro", "amount": 500_000.0, "applied_total": 400_000.0,
        "unapplied_amount": 100_000.0, "bank_verified": False, "cash_holding_id": "", "receipt_date": "2026-10-01",
        "allocations": [], "effects_done": True, "deposit_credited": True})
    r = await klien.post("/api/ar-receipts", headers=siap["h_fin"], json=_kw(P, 80_000, jadikan_titipan=True,
                                                                             account_id=siap["T"]))
    assert r.status_code == 200, r.text
    assert await _rinci(P) == (80_000, 80_000, 0)                         # dulu: siap 0 / menunggu 80.000
    await invarian(db, P)


async def test_G5A_R2_U3_uang_muka_tunai_belum_disetor_pindah_ke_titipan_tetap_menunggu(klien, db, siap):
    from services import ar_receipt_service as ars
    from services import dispatch_payment_gate as dpg
    P = await _pelanggan(db, siap)
    a = await _pesanan(db, P, 100_000, status="approved", term="CBD")
    r = await klien.post("/api/ar-receipts", headers=siap["h_sls"], json=_kw(
        P, 100_000, "cash", allocations=[{"order_id": a["id"], "amount": 100_000}]))
    assert r.status_code == 200, r.text
    rc = r.json()
    await db.sales_orders.update_one({"id": a["id"]}, {"$set": {"status": "cancelled"}})               # FIXTURE batal
    assert await ars.uang_muka_pesanan_batal_ke_titipan(a["id"], {"name": "uji"}, "uji batal") == 100_000
    assert await _rinci(P) == (100_000, 0, 100_000)                       # dulu: siap 100.000
    await invarian(db, P)
    from services import customer_deposit_service as cds
    entri = (await cds.rincian(P, KSC))["pending"]
    assert [(x["receipt_id"], x["sebab"], x["amount"]) for x in entri] == [(rc["id"], cds.SEBAB_TUNAI, 100_000)]
    b = await _pesanan(db, P, 100_000, status="approved", term="CBD")
    r = await klien.post("/api/ar-receipts", headers=siap["h_fin"], json=_kw(
        P, 0, use_deposit_amount=100_000, allocations=[{"order_id": b["id"], "amount": 100_000}]))
    assert r.status_code == 400 and "menunggu kepastian" in r.text, r.text
    r = await klien.post("/api/cash-deposits", headers=siap["h_sls"], json={"amount": 100_000, "note": "setor"})
    assert r.status_code == 200, r.text
    r = await klien.post(f"/api/cash-deposits/{r.json()['id']}/receive", headers=siap["h_fin"],
                         json={"account_id": siap["K"]})
    assert r.status_code == 200, r.text
    assert await _rinci(P) == (100_000, 100_000, 0)
    await invarian(db, P)
    r = await klien.post("/api/ar-receipts", headers=siap["h_fin"], json=_kw(
        P, 0, use_deposit_amount=100_000, allocations=[{"order_id": b["id"], "amount": 100_000}]))
    assert r.status_code == 200, r.text
    assert not (await dpg.evaluate(await db.sales_orders.find_one({"id": b["id"]}, {"_id": 0})))["blocked"]


async def test_G5A_R2_U4_pemakaian_bersamaan_tidak_memakan_ember_menunggu(klien, db, siap, monkeypatch):
    from services import customer_deposit_service as cds
    P = await _pelanggan(db, siap)
    r = await klien.post("/api/ar-receipts", headers=siap["h_fin"], json=_kw(
        P, 100_000, "giro", jadikan_titipan=True, giro_due_date="2026-12-31", account_id=siap["T"]))
    assert r.status_code == 200, r.text
    r = await klien.post("/api/ar-receipts", headers=siap["h_fin"], json=_kw(P, 100_000, jadikan_titipan=True,
                                                                             account_id=siap["T"]))
    assert r.status_code == 200, r.text
    assert await _rinci(P) == (200_000, 100_000, 100_000)
    await invarian(db, P)
    s1, s2 = await _pesanan(db, P, 100_000), await _pesanan(db, P, 100_000)
    asli, tiba, ev = cds.periksa_cukup, {"n": 0}, asyncio.Event()

    async def tahan(cid, eid, amount):   # kedua permintaan lolos pemeriksaan awal sebelum salah satunya menulis
        out = await asli(cid, eid, amount)
        tiba["n"] += 1
        if tiba["n"] >= 2:
            ev.set()
        try:
            await asyncio.wait_for(ev.wait(), 5)
        except asyncio.TimeoutError:
            pass
        return out
    monkeypatch.setattr(cds, "periksa_cukup", tahan)
    hasil = await asyncio.gather(*[klien.post("/api/ar-receipts", headers=siap["h_fin"], json=_kw(
        P, 0, use_deposit_amount=100_000, allocations=[{"order_id": s["id"], "amount": 100_000}])) for s in (s1, s2)])
    monkeypatch.setattr(cds, "periksa_cukup", asli)
    assert tiba["n"] == 2
    assert sorted(x.status_code for x in hasil) == [200, 409], [x.text for x in hasil]
    assert await _rinci(P) == (100_000, 0, 100_000)                       # giro belum cair tidak terpakai
    await invarian(db, P)
