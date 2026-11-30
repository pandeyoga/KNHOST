"""G5-A putaran perbaikan 1 — T2 I-1 (keputusan lead): titipan dari uang yang BELUM PASTI boleh dicatat tetapi BELUM BISA
DIPAKAI sampai sumbernya pasti (sejalan M3 "Kamis" / 10-CC-01).

Belum pasti (`customer_deposit_service.menunggu`, per kwitansi asal yang menyisakan titipan):
  * tunai belum disetor — kwitansi tunai yang uangnya titipan di tangan pencatat (`cash_holdings` belum `disetor`), kecuali
    PT berdasar `tercatat` memilih `finance.tunai_belum_disetor_dihitung` (aturan gerbang bayar yang sama);
  * giro belum cair — kwitansi giro/cek yang belum terverifikasi bank;
  * transfer belum cocok mutasi bank — kwitansi non-tunai yang belum terverifikasi bank, di PT berdasar `terverifikasi`
    (`finance.tahan_kirim_dasar_bayar`; PT berdasar `tercatat` menganggap transfer tercatat sudah dibayar — aturan yang
    sama dengan pembayaran langsung ke pesanan).
Berlaku untuk "Terima titipan" DAN kelebihan kwitansi biasa. Titipan menunggu: tidak bisa dialokasikan (kwitansi pakai
titipan, keputusan selisih, kasus), tidak mengurangi eksposur kredit, tidak membuka tahan bayar; layar menulis "siap
pakai" vs "menunggu kepastian".

Hitung tangan (PT `ent_ksc`, `pembayaran.sales_terima_tunai = titipan`):
  U1 sales tunai titipan 150.000 → titipan 150.000 = siap 0 + menunggu 150.000 (tunai belum disetor); pakai 100.000 → 400;
     eksposur: titipan dihitung 0. Setoran 150.000 diterima → siap 150.000; pakai 100.000 → siap 50.000; eksposur −50.000.
  U2 sales tunai 120.000 untuk pesanan 100.000 → kelebihan 20.000 menunggu.
  U3 giro titipan 70.000 (Finance) → menunggu (giro belum cair) sampai terverifikasi bank.
  U4 PT berdasar `terverifikasi`: transfer titipan 80.000 → menunggu (transfer belum cocok mutasi bank) → terverifikasi → siap
     (R2: transfer 30.000 yang dicatat sebelum PT pindah dasar tetap siap).

    python -m pytest backend/tests_mem/test_G5A_R1_T2_titipan_menunggu.py -n 0 -q -p no:cacheprovider
"""
from __future__ import annotations

import itertools
import uuid

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"
_n = itertools.count(1)
SIMPAN: dict = {}


def _id(awal: str) -> str:
    return f"{awal}_g5r1t_{uuid.uuid4().hex[:8]}"


async def _rekening(klien, h, **isi) -> str:
    body = {"account_type": "bank", "bank_name": "BCA", "purposes": ["penerimaan_pelanggan"],
            "payment_method_codes": ["transfer"], "holder_name": "PT Kain Suka Cita", "entity_id": KSC, **isi}
    r = await klien.post("/api/bank-accounts", headers=h, json=body)
    assert r.status_code == 200, r.text
    return r.json()["id"]


async def _setel(klien, h, key, value):
    r = await klien.put("/api/config/values", headers=h, json={"items": [{
        "key": key, "value": value, "scope_type": "entity", "scope_id": KSC, "reason": "uji G5-A R1"}]})
    assert r.status_code == 200, r.text


@pytest.fixture(scope="module")
async def siap(klien, db, kepala_admin, akun, sesi):
    T = await _rekening(klien, kepala_admin, name="BCA G5R1T", account_number="563-000-0001",
                        payment_method_codes=["transfer", "giro"], default_receiving_methods=["transfer"])
    K = await _rekening(klien, kepala_admin, name="Kas Kecil G5R1T", account_type="cash", bank_name="",
                        payment_method_codes=["cash"], default_receiving_methods=["cash"])
    P = _id("cus")
    await db.customers.insert_one({"id": P, "name": "Toko G5R1T", "entity_id": KSC, "status": "active"})   # FIXTURE
    await _setel(klien, kepala_admin, "pembayaran.sales_terima_tunai", "titipan")
    fin, sls = await akun("finance"), await akun("sales")
    await db.customers.update_one({"id": P}, {"$set": {"assigned_sales_id": sls["id"]}})              # FIXTURE
    return {"h": kepala_admin, "T": T, "K": K, "P": P, "fin": fin, "sls": sls,
            "h_fin": await sesi(fin), "h_sls": await sesi(sls)}


async def _pesanan(db, cid, total) -> dict:
    from services import gl_service as gl
    so = {"id": _id("so"), "number": f"SO-G5R1T-{next(_n)}", "entity_id": KSC, "customer_id": cid,
          "customer_name": "Toko", "status": "shipped", "grand_total": float(total), "ppn_amount": 0.0, "payments": [],
          "paid_total": 0, "payment_status": "unpaid", "payment_term_code": "NET30", "items": [], "created_at": now_iso(),
          "payment_method_code": "", "receiving_account_id": "", "receiving_account": {}}
    await db.sales_orders.insert_one(dict(so))                                                         # FIXTURE
    assert await gl.post_sales_order(so)
    return so


def _kw(siap, amount, method="transfer", **lain) -> dict:
    return {"customer_id": siap["P"], "amount": amount, "method": method, "entity_id": KSC,
            "reference_no": f"TRF-G5R1T-{next(_n)}", **lain}


async def _deposit(klien, siap) -> dict:
    r = await klien.get("/api/ar-receipts/deposit", headers=siap["h_fin"], params={"customer_id": siap["P"]})
    assert r.status_code == 200, r.text
    return r.json()


async def _eksposur_titipan(siap) -> float:
    from services import credit_gate
    hasil = await credit_gate.evaluate(customer_id=siap["P"], entity_id=KSC, checkpoint=credit_gate.PERIKSA_ULANG,
                                       order_amount=0.0)
    return hasil["exposure"]["deposit"]


async def test_G5A_R1_T2_U1_tunai_belum_disetor_menunggu_lalu_siap(klien, db, siap):
    r = await klien.post("/api/ar-receipts", headers=siap["h_sls"], json=_kw(siap, 150_000, "cash", jadikan_titipan=True))
    assert r.status_code == 200, r.text
    d = await _deposit(klien, siap)
    assert (d["deposit_balance"], d["deposit_ready"], d["deposit_pending"]) == (150_000, 0, 150_000)
    assert d["pending"][0]["sebab"] == "tunai belum disetor" and d["pending"][0]["amount"] == 150_000
    assert await _eksposur_titipan(siap) == 0
    so = await _pesanan(db, siap["P"], 200_000)
    r = await klien.post("/api/ar-receipts", headers=siap["h_fin"], json=_kw(
        siap, 0, use_deposit_amount=100_000, allocations=[{"order_id": so["id"], "amount": 100_000}]))
    assert r.status_code == 400, r.text
    assert "menunggu kepastian" in r.json()["detail"] and "tunai belum disetor" in r.json()["detail"]
    np = (await klien.get(f"/api/customers/{siap['P']}/net-position", headers=siap["h_fin"])).json()["by_entity"][0]
    assert (np["titipan"], np["titipan_siap"], np["titipan_menunggu"]) == (150_000, 0, 150_000)
    r = await klien.post("/api/cash-deposits", headers=siap["h_sls"], json={"amount": 150_000, "note": "setor"})
    assert r.status_code == 200, r.text
    r = await klien.post(f"/api/cash-deposits/{r.json()['id']}/receive", headers=siap["h_fin"],
                         json={"account_id": siap["K"]})
    assert r.status_code == 200, r.text
    d = await _deposit(klien, siap)
    assert (d["deposit_ready"], d["deposit_pending"]) == (150_000, 0)
    r = await klien.post("/api/ar-receipts", headers=siap["h_fin"], json=_kw(
        siap, 0, use_deposit_amount=100_000, allocations=[{"order_id": so["id"], "amount": 100_000}]))
    assert r.status_code == 200, r.text
    assert await _eksposur_titipan(siap) == 50_000
    SIMPAN["so"] = so


async def test_G5A_R1_T2_U2_kelebihan_tunai_belum_disetor_ikut_menunggu(klien, db, siap):
    so = await _pesanan(db, siap["P"], 100_000)
    r = await klien.post("/api/ar-receipts", headers=siap["h_sls"], json=_kw(
        siap, 120_000, "cash", allocations=[{"order_id": so["id"], "amount": 100_000}]))
    assert r.status_code == 200, r.text
    d = await _deposit(klien, siap)
    assert (d["deposit_balance"], d["deposit_ready"], d["deposit_pending"]) == (70_000, 50_000, 20_000)


async def test_G5A_R1_T2_U3_giro_belum_cair_menunggu(klien, db, siap):
    r = await klien.post("/api/ar-receipts", headers=siap["h_fin"], json=_kw(
        siap, 70_000, "giro", jadikan_titipan=True, giro_due_date="2026-12-31", account_id=siap["T"]))
    assert r.status_code == 200, r.text
    d = await _deposit(klien, siap)
    assert (d["deposit_ready"], d["deposit_pending"]) == (50_000, 90_000)
    assert {x["sebab"] for x in d["pending"]} == {"tunai belum disetor", "giro belum cair"}
    await db.ar_receipts.update_one({"id": r.json()["id"]}, {"$set": {"bank_verified": True}})   # FIXTURE: giro cair
    d = await _deposit(klien, siap)
    assert (d["deposit_ready"], d["deposit_pending"]) == (120_000, 20_000)


async def test_G5A_R1_T2_U4_transfer_belum_cocok_mutasi_di_PT_terverifikasi(klien, db, siap):
    r = await klien.post("/api/ar-receipts", headers=siap["h_fin"], json=_kw(siap, 30_000, jadikan_titipan=True))
    assert r.status_code == 200, r.text                                  # dasar `tercatat`: transfer tercatat = pasti
    assert (await _deposit(klien, siap))["deposit_pending"] == 20_000
    await _setel(klien, siap["h"], "finance.tahan_kirim_dasar_bayar", "terverifikasi")
    try:
        r = await klien.post("/api/ar-receipts", headers=siap["h_fin"], json=_kw(siap, 80_000, jadikan_titipan=True))
        assert r.status_code == 200, r.text
        d = await _deposit(klien, siap)
        assert "transfer belum cocok mutasi bank" in {x["sebab"] for x in d["pending"]}
        # G5-A R2 — kepastian dinilai SAAT uang masuk: transfer 30.000 yang dicatat di dasar `tercatat` tetap siap
        # (R1 dulu ikut menguncinya sesudah PT pindah dasar — "kunci hantu", probe Q1a)
        assert d["deposit_pending"] == 20_000 + 80_000
        await db.ar_receipts.update_many({"customer_id": siap["P"], "method": "transfer"},
                                         {"$set": {"bank_verified": True}})                            # FIXTURE: cocok
        assert (await _deposit(klien, siap))["deposit_pending"] == 20_000
    finally:
        await _setel(klien, siap["h"], "finance.tahan_kirim_dasar_bayar", "tercatat")


async def test_G5A_R1_T2_U5_keputusan_selisih_dan_kasus_hanya_titipan_siap(db, siap):
    from services import customer_deposit_service as cds
    from services import finance_case_actions as fca
    r = await cds.rincian(siap["P"], KSC)
    assert r["menunggu"] == 20_000 and r["siap"] == round(r["saldo"] - 20_000, 2)
    case = {"id": "fc_r1", "number": "KAS-R1", "entity_id": KSC, "customer_id": siap["P"]}
    for cek, isi in ((fca._cek_refund_pelanggan, {"amount": r["siap"] + 1_000}),                     # noqa: SLF001
                     (fca._cek_alokasi_uang_muka, {"allocations": [{"order_id": SIMPAN["so"]["id"],   # noqa: SLF001
                                                                    "amount": r["siap"] + 1_000}]})):
        with pytest.raises(fca.CaseActionError) as e:
            await cek(case, {**isi, "customer_id": siap["P"], "account_id": siap["K"]})
        assert "menunggu kepastian" in str(e.value) and "tunai belum disetor" in str(e.value), str(e.value)


async def test_G5A_R1_T2_U6_keputusan_selisih_alokasi_hanya_titipan_siap(klien, db, siap):
    """Pelanggan Q baru: kwitansi tunai sales 130.000 untuk pesanan 100.000 → kelebihan 30.000 belum disetor (siap 0).
    Keputusan selisih "alokasikan" 30.000 ke pesanan lain → ditolak berkalimat; titipan Q tetap 30.000 menunggu."""
    from services import customer_deposit_service as cds
    from services import payment_variance_service as pvs
    Q = _id("cus")
    await db.customers.insert_one({"id": Q, "name": "Toko G5R1T Q", "entity_id": KSC, "status": "active",
                                   "assigned_sales_id": siap["sls"]["id"]})                            # FIXTURE
    so1, so2 = await _pesanan(db, Q, 100_000), await _pesanan(db, Q, 50_000)
    r = await klien.post("/api/ar-receipts", headers=siap["h_sls"], json={
        **_kw(siap, 130_000, "cash", allocations=[{"order_id": so1["id"], "amount": 100_000}]), "customer_id": Q})
    assert r.status_code == 200, r.text
    with pytest.raises(pvs.VarianceError) as e:
        await pvs.decide_receipt(r.json()["id"], {"kind": "allocate", "reason_code": "customer_overtransfer",
                                                  "note": "uji R1", "allocations": [{"order_id": so2["id"],
                                                                                     "amount": 30_000}]}, siap["fin"])
    assert "menunggu kepastian" in str(e.value) and "tunai belum disetor" in str(e.value), str(e.value)
    assert (await cds.rincian(Q, KSC))["menunggu"] == 30_000
