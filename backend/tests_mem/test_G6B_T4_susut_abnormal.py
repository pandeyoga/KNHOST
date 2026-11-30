"""G6-B T4 (MK-2; laporan 15 N9-05, usulan §2.5-5; keputusan O9-5 "susut di atas toleransi yang tidak diklaim → beban
kerugian, bisa diubah per PT") — klaim selisih diputus "terima dengan catatan" pada PT ber-pengaturan
`makloon.susut_di_atas_toleransi = ke_beban`: nilai susut DI ATAS toleransi keluar dari nilai roll yang masih ada ke akun
pemetaan `makloon.beban_susut_abnormal` (tanpa bawaan, H4). Bawaan `ke_hpp` = perilaku lama (tanpa jurnal).

Hitungan tangan (fixture): perkiraan 1.000 yd, toleransi 3 %, hasil 800 yd, nilai hasil Rp 9.700.000 (biaya roll
12.125/yd). Hasil wajar = 1.000 × 97 % = 970 yd → susut di atas toleransi 170 yd. Nilai per yd wajar = 9.700.000 ÷ 970
= 10.000 → susut abnormal Rp 1.700.000 → tarif 1.700.000 ÷ 800 = 2.125/yd. Roll A 400 yd di gudang turun 850.000 (biaya
10.000); roll B 400 yd sudah terkirim → 850.000 tetap di harga pokok penjualan (tidak dijurnal).
"""
import uuid
from contextlib import asynccontextmanager

import pytest
from fastapi import HTTPException

from core_utils import now_iso

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"
ADMIN = {"name": "Uji G6-B T4", "id": "u_g6b_t4"}
AKUN = "6-4000"


def uid(awalan: str) -> str:
    return f"{awalan}_g6bt4_{uuid.uuid4().hex[:8]}"


def baris(je):
    out = {}
    for ln in je["lines"]:
        d, c = out.get(ln["account_code"], (0.0, 0.0))
        out[ln["account_code"]] = (round(d + float(ln.get("debit") or 0), 2), round(c + float(ln.get("credit") or 0), 2))
    return out


async def jurnal(db, mko):
    return await db.journal_entries.find_one({"source_type": "makloon_susut_abnormal", "source_id": f"{mko}:1",
                                             "status": {"$ne": "void"}}, {"_id": 0})


@asynccontextmanager
async def perlakuan(nilai, *, effective_from=""):
    from services import config_resolver as resolver
    await resolver.set_value("makloon.susut_di_atas_toleransi", nilai, scope_type="entity", scope_id=KSC,
                             reason="uji G6-B T4 susut", actor="uji", effective_from=effective_from)
    try:
        yield
    finally:
        await resolver.clear_layer("makloon.susut_di_atas_toleransi", scope_type="entity", scope_id=KSC, actor="uji",
                                   reason="pulihkan uji G6-B T4")


@asynccontextmanager
async def terpetakan():
    from services import gl_mapping_service as glm
    await glm.set_mapping("makloon.beban_susut_abnormal", KSC, AKUN, "uji G6-B T4", ADMIN)
    try:
        yield
    finally:
        await glm.reset_mapping("makloon.beban_susut_abnormal", KSC, "pulihkan uji G6-B T4", ADMIN)


async def spk(db, *, a="available", diajukan=True):
    from services import gl_service as gl
    await gl.seed_default_coa()
    mko, ra, rb = uid("mko"), uid("rollA"), uid("rollB")
    for rid, st in ((ra, a), (rb, "delivered")):
        await db.inventory_rolls.insert_one({"id": rid, "roll_no": rid[-6:], "product_id": "p_out_t4", "status": st,
                                             "length_initial": 400.0,
                                             "length_remaining": 0.0 if st == "delivered" else 400.0,
                                             "unit_cost": 12_125.0, "base_unit_cost": 12_125.0, "unit": "yard",
                                             "owner_entity_id": KSC, "warehouse_id": "wh_t4",
                                             "bucket_ref": {"id": f"{mko}:2"}})
    klaim = {"status": "pending_approval" if diajukan else "open", "required": True,
             "action": "terima_catatan" if diajukan else "", "amount": 0.0, "reason": "mitra tetap dipakai",
             "variance_pct": -20.0, "tolerance_pct": 3.0, "shortfall_qty": 200.0, "unit": "yard",
             "unit_value": 12_125.0, "amount_suggested": 2_425_000.0, "history": []}
    step = {"seq": 1, "status": "received", "makloon_id": "mk_t4", "makloon_name": "Pencelup T4", "output_unit": "yard",
            "expected_output_qty": 1_000.0, "actual_output_qty": 800.0, "output_value": 9_700_000.0,
            "byproduct_value": 0.0, "received_at": now_iso(), "tolerance_pct": 3.0,
            "lots": [{"roll_id": ra, "length": 400.0}, {"roll_id": rb, "length": 400.0}], "claim": klaim}
    await db.makloon_orders.insert_one({"id": mko, "mko_number": f"KSC/MKO-{mko[-5:]}", "entity_id": KSC,
                                        "status": "partially_received", "steps": [step], "timeline": [],
                                        "created_at": now_iso()})
    from services import posting_registry as preg   # jurnal terima hasil langkah sudah terbit sebelum klaim diputus
    await preg.durable_makloon_step(await db.makloon_orders.find_one({"id": mko}, {"_id": 0}), 1)
    return mko, ra, rb


async def biaya(db, rid):
    return round(float((await db.inventory_rolls.find_one({"id": rid}, {"_id": 0}))["unit_cost"]), 4)


async def test_G6B_T4_U0_hitungan_nilai_susut_abnormal():
    from services.makloon_ap_service import nilai_susut_abnormal
    step = {"expected_output_qty": 1000, "actual_output_qty": 800, "output_value": 9_700_000}
    n = nilai_susut_abnormal(step, {"tolerance_pct": 3})
    assert (n["allowed_qty"], n["abnormal_qty"], n["value"]) == (970.0, 170.0, 1_700_000.0)
    assert nilai_susut_abnormal({**step, "actual_output_qty": 975}, {"tolerance_pct": 3})["value"] == 0.0


async def test_G6B_T4_U1_bawaan_ke_hpp_tanpa_jurnal(db):
    from services import makloon_claim_service as mclaim
    mko, ra, _ = await spk(db)
    await mclaim.approve_claim(mko, 1, actor="Manajer Uji")
    assert await jurnal(db, mko) is None and await biaya(db, ra) == 12_125.0
    eff = (await db.makloon_orders.find_one({"id": mko}, {"_id": 0}))["steps"][0]["claim"]["effect"]
    assert eff["accounting_effect"] == "none" and eff["susut_abnormal"]["perlakuan"] == "ke_hpp"


async def test_G6B_T4_U2_ke_beban_akun_kosong_ditolak_tanpa_tulisan(db):
    from services import makloon_claim_service as mclaim
    mko, ra, _ = await spk(db, diajukan=False)
    async with perlakuan("ke_beban"):
        with pytest.raises(HTTPException) as e:
            await mclaim.propose_claim(mko, 1, action="terima_catatan", reason="mitra tetap dipakai", actor="Staf")
        assert e.value.status_code == 409 and "belum dipetakan" in e.value.detail
    # Diajukan saat masih ke HPP, pengaturan diubah sebelum diputus → ditolak saat diputus, klaim tetap menunggu.
    await mclaim.propose_claim(mko, 1, action="terima_catatan", reason="mitra tetap dipakai", actor="Staf")
    async with perlakuan("ke_beban"):
        with pytest.raises(HTTPException) as e:
            await mclaim.approve_claim(mko, 1, actor="Manajer Uji")
    assert e.value.status_code == 409
    o = await db.makloon_orders.find_one({"id": mko}, {"_id": 0})
    assert o["steps"][0]["claim"]["status"] == "pending_approval"
    assert await jurnal(db, mko) is None and await biaya(db, ra) == 12_125.0


async def test_G6B_T4_U3_ke_beban(db):
    from services import makloon_claim_service as mclaim
    mko, ra, rb = await spk(db)
    async with perlakuan("ke_beban"), terpetakan():
        await mclaim.approve_claim(mko, 1, actor="Manajer Uji")
    assert baris(await jurnal(db, mko)) == {AKUN: (850_000.0, 0.0), "1-1300": (0.0, 850_000.0)}
    assert (await biaya(db, ra), await biaya(db, rb)) == (10_000.0, 12_125.0)
    st = (await db.makloon_orders.find_one({"id": mko}, {"_id": 0}))["steps"][0]
    sa = st["claim"]["effect"]["susut_abnormal"]
    assert (sa["perlakuan"], sa["value"], sa["inventory_amount"], sa["out_amount"]) == \
        ("ke_beban", 1_700_000.0, 850_000.0, 850_000.0)
    assert st["claim"]["effect"]["accounting_effect"] == "abnormal_loss_expense" and st["gl_status"] == "posted"


async def test_G6B_T4_U4_roll_di_mitra_ke_wip_rekon_tetap(db):
    from services import makloon_claim_service as mclaim
    from services import makloon_rekon_service as rekon
    mko, ra, _ = await spk(db, a="subcon")
    awal = (await rekon.rekonsiliasi(KSC))["wip"]["selisih"]
    async with perlakuan("ke_beban"), terpetakan():
        await mclaim.approve_claim(mko, 1, actor="Manajer Uji")
    assert baris(await jurnal(db, mko)) == {AKUN: (850_000.0, 0.0), "1-1350": (0.0, 850_000.0)}
    assert (await rekon.rekonsiliasi(KSC))["wip"]["selisih"] == awal


async def test_G6B_T4_U5_bertanggal_pada_tanggal_terima(db):
    import datetime as _dt

    from services import makloon_claim_service as mclaim
    from services.book_date import tanggal_buku
    besok = (_dt.date.fromisoformat(tanggal_buku()) + _dt.timedelta(days=1)).isoformat()
    mko, ra, _ = await spk(db)
    async with perlakuan("ke_beban", effective_from=besok), terpetakan():
        await mclaim.approve_claim(mko, 1, actor="Manajer Uji")
    assert await jurnal(db, mko) is None and await biaya(db, ra) == 12_125.0


async def test_G6B_T4_U6_jurnal_gagal_lalu_ulang_tepat_sekali(db, paksa_jurnal_gagal):
    from services import makloon_claim_service as mclaim
    from services import posting_registry as preg
    mko, ra, _ = await spk(db)
    async with perlakuan("ke_beban"), terpetakan():
        async with paksa_jurnal_gagal("sisip", source_type="makloon_susut_abnormal"):
            await mclaim.approve_claim(mko, 1, actor="Manajer Uji")
        o = await db.makloon_orders.find_one({"id": mko}, {"_id": 0})
        assert o["steps"][0]["claim"]["status"] == "approved" and o["steps"][0]["gl_status"] == "failed"
        await preg.durable_makloon_step(o, 1, raise_on_fail=True)
        await preg.durable_makloon_step(await db.makloon_orders.find_one({"id": mko}, {"_id": 0}), 1)
    n = await db.journal_entries.count_documents({"source_type": "makloon_susut_abnormal", "source_id": f"{mko}:1",
                                                  "status": {"$ne": "void"}})
    assert n == 1 and await biaya(db, ra) == 10_000.0
