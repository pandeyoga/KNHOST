"""G5-B T9 (F8; rancangan vendor biaya §5.8, §8 VB-4 U3; O5-2) — batas biaya kas keluar manual di PT yang memakai tagihan
biaya: di atas batas diarahkan ke tagihan biaya.

Alur lewat API (`POST /api/cash-transactions`, Setujui pengajuan kas keluar manual). Fixture disisipkan langsung
(dicatat sebagai fixture): rekening `rek_g5b9`.
Hitungan tangan: batas Rp 500.000 di PT KSC (tagihan biaya aktif) → kas keluar Operasional Rp 499.000 tercatat (Dr 6-4000);
Rp 600.000 → 409 (tanpa kas); kas masuk Rp 600.000 tetap tercatat; PT dengan tagihan biaya mati → Rp 600.000 tercatat.
"""
import pytest

from core_utils import now_iso
from pembantu import jumlah
from services import config_resolver as resolver

KSC = "ent_ksc"


@pytest.fixture(scope="module")
async def siap(klien, kepala_admin, db):
    await resolver.set_value("tagihan_biaya.aktif", True, scope_type="entity", scope_id=KSC, reason="uji G5-B T9")
    await db.bank_accounts.insert_one({"id": "rek_g5b9", "name": "Kas Besar G5B9", "entity_id": KSC,
                                       "account_type": "bank", "cash_type": "kas_besar", "is_active": True,
                                       "opening_balance": 50_000_000})
    return {}


def _kas(amount, direction="out", category="Operasional", **kw):
    return {"direction": direction, "amount": amount, "category": category, "description": "biaya uji F8",
            "cash_type": "kas_besar", "account_id": "rek_g5b9", "txn_date": now_iso()[:10], **kw}


async def _batas(nilai):
    await resolver.set_value("kas.batas_biaya_tanpa_tagihan", nilai, scope_type="entity", scope_id=KSC,
                             reason="uji G5-B T9")


async def test_G5B_T9_U1_kas_manual_biaya_di_atas_batas_ditolak(klien, kepala_admin, db, siap):
    await _batas(500_000)
    n0 = await jumlah("cash_transactions", {"ref_type": "manual"})
    r = await klien.post("/api/cash-transactions", headers=kepala_admin, json=_kas(499_000))
    assert r.status_code in (200, 201), r.text
    r = await klien.post("/api/cash-transactions", headers=kepala_admin, json=_kas(600_000))
    assert r.status_code == 409 and "tagihan biaya" in r.text and "Rp 500.000" in r.text.replace(" ", " "), r.text
    assert await jumlah("cash_transactions", {"ref_type": "manual"}) == n0 + 1
    r = await klien.post("/api/cash-transactions", headers=kepala_admin, json=_kas(600_000, direction="in",
                                                                                 category="Pendapatan lain"))
    assert r.status_code in (200, 201), r.text
    r = await klien.get("/api/cash-out-requests/batas", headers=kepala_admin, params={"entity_id": KSC})
    assert r.status_code == 200 and r.json()["batas_biaya"] == 500_000, r.text


async def test_G5B_T9_U2_pt_tanpa_tagihan_biaya_dan_batas_nol_tidak_terkena(klien, kepala_admin, db, siap):
    from services import cash_ledger as cl
    await resolver.set_value("tagihan_biaya.aktif", False, scope_type="entity", scope_id=KSC, reason="uji G5-B T9")
    try:
        assert await cl.batas_biaya_berlaku(KSC) == 0
        r = await klien.post("/api/cash-transactions", headers=kepala_admin, json=_kas(600_000))
        assert r.status_code in (200, 201), r.text
    finally:
        await resolver.set_value("tagihan_biaya.aktif", True, scope_type="entity", scope_id=KSC, reason="uji G5-B T9")
    await _batas(0)
    r = await klien.post("/api/cash-transactions", headers=kepala_admin, json=_kas(700_000))
    assert r.status_code in (200, 201), r.text
    await _batas(500_000)
    # kategori bukan beban (Prive → ekuitas) tidak terkena; kas masuk tidak terkena
    await cl.batas_biaya_kas_manual(KSC, "out", "prive", 900_000)
    await cl.batas_biaya_kas_manual(KSC, "in", "Operasional", 900_000)
    with pytest.raises(cl.CashRejected):
        await cl.batas_biaya_kas_manual(KSC, "out", "Sewa", 900_000)


async def test_G5B_T9_U3_pengajuan_menunggu_ikut_dijaga_saat_disetujui(klien, kepala_admin, akun, sesi, db, siap):
    await _batas(0)
    # di atas batas kas keluar manual (Rp 1.000.000) → pengajuan menunggu orang kedua
    r = await klien.post("/api/cash-transactions", headers={**kepala_admin, "Idempotency-Key": "g5b9-pkk-1"},
                         json=_kas(1_500_000))
    assert r.status_code == 202, r.text
    req = r.json()["request"]
    await _batas(1_000_000)
    h2 = await sesi(await akun("finance"))
    r = await klien.post(f"/api/cash-out-requests/{req['id']}/approve", headers=h2)
    assert r.status_code == 409 and "tagihan biaya" in r.text and "tetap menunggu" in r.text, r.text
    assert (await db.cash_out_requests.find_one({"id": req["id"]}))["status"] == "menunggu_persetujuan"
    await _batas(500_000)


async def test_G5B_T9_U4_kartu_asisten_kas_manual_sama(db, siap):
    from services import ai_cards

    class _Api:
        entity_header = KSC

        async def call(self, *a, **kw):
            return []
    with pytest.raises(Exception) as e:
        await ai_cards._prep_cash_manual(_Api(), {"account_id": "rek_g5b9", "direction": "out", "amount": 600_000,
                                                  "category": "operasional", "description": "biaya uji"})
    assert getattr(e.value, "status_code", 0) == 409 and "tagihan biaya" in str(getattr(e.value, "detail", e.value))
    with pytest.raises(Exception) as e:   # di bawah batas: lolos F8, berhenti di rekening stub (bukti urutan)
        await ai_cards._prep_cash_manual(_Api(), {"account_id": "rek_g5b9", "direction": "out", "amount": 400_000,
                                                  "category": "operasional", "description": "biaya uji"})
    assert getattr(e.value, "status_code", 0) == 400
