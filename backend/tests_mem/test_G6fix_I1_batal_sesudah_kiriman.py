"""Tinjauan akhir G6 kursi makloon I-1 — batal SPK sesudah kiriman per kiriman (G6-B O9-4): retur bahan dan susut/hilang
bahan di mitra memakai nilai bahan yang MASIH di mitra (nilai roll `subcon` langkah = buku pembantu WIP), bukan nilai bahan
saat dikirim (`material_value`). Probe peninjau PK1 dan PK2 diangkat ke sini.

Kerangka SPK dari G6-B T5: benang 1.000 kg @ Rp 40.000 = Rp 40.000.000 di mitra, perkiraan hasil 5.000 yd. Kiriman 1 =
2.000 yd → f 0,4 → 400 kg = Rp 16.000.000 keluar dari WIP lewat jurnal terima kiriman; sisa di mitra 600 kg = Rp 24.000.000.

Hitungan tangan:
  * Retur utuh: pembalik kirim bahan Dr 1-1300 / Cr 1-1350 = Rp 24.000.000 (dulu 40.000.000); WIP SPK = 0.
  * Retur sebagian 300 kg (roll dipecah) = 300 × 40.000 = Rp 12.000.000 (dulu 40 jt × 300 ÷ 600 = 20 jt); sisa 300 kg =
    Rp 12.000.000 tetap di mitra; retur sisanya Rp 12.000.000 → WIP SPK 0.
  * Susut 600 kg, toleransi 10 %: dasar toleransi = bahan dikirim 1.000 kg (kembali 0 + di mitra 600 + susut 0 + dipakai
    kiriman 400) → 100 kg dalam toleransi (dulu 60 kg). Nilai susut Rp 24.000.000 (dulu 40 jt): beban 24 jt × 100/600 =
    Rp 4.000.000, klaim mitra (1-1260) Rp 20.000.000 (dulu 36 jt × … — mitra ditagih berlebih).
Asersi bersama: rekon MK-1 WIP (buku besar − buku pembantu) tidak bergeser.
"""
from __future__ import annotations

import pytest

from test_G6B_T5_kiriman_sebagian import jumlah, kiriman, langkah, mode, sisa_mitra, spk, wip_spk  # noqa: F401
from test_MK0_makloon_cepat import KSC, _filter_larik, rantai  # noqa: F401

pytestmark = pytest.mark.anyio


async def _batal_sesudah_kiriman(klien, h, db, d):
    from services.makloon_order_service import cancel_order
    async with mode("per_kiriman"):
        mko = await spk(klien, h, db, d)
        await kiriman(db, d, mko, 2_000)
    assert await sisa_mitra(db, mko) == (600.0, 24_000_000.0)
    with _filter_larik():
        await cancel_order(mko, reason="mitra berhenti produksi", actor_name="Uji G6fix I-1")
    return mko


async def _pembalik(db, mko, part=""):
    sid = f"{mko}:1" + (f":{part}" if part else "")
    je = await db.journal_entries.find_one({"source_type": "subcon_issue_reversal", "source_id": sid,
                                            "status": {"$ne": "void"}}, {"_id": 0})
    assert je, f"jurnal pembalik {sid} tidak terbit"
    return je


async def test_I1_PK1_retur_utuh_sesudah_kiriman_memakai_nilai_sisa(klien, kepala_admin, db, rantai):
    from services import makloon_rekon_service as rekon
    from services.makloon_order_service import return_cancelled_material
    awal = (await rekon.rekonsiliasi(KSC))["wip"]["selisih"]
    mko = await _batal_sesudah_kiriman(klien, kepala_admin, db, rantai)
    with _filter_larik():
        await return_cancelled_material(mko, 1, reason="sisa benang ditarik pulang", actor_name="Uji G6fix I-1")
    s = await langkah(db, mko)
    ret = s["material_returns"][0]
    rolls = await db.inventory_rolls.find({"id": {"$in": ret["roll_ids"]}}, {"_id": 0}).to_list(50)
    nilai_roll = round(sum(float(r["length_remaining"]) * float(r["unit_cost"]) for r in rolls), 2)
    assert (ret["qty"], ret["value"], nilai_roll) == (600.0, 24_000_000.0, 24_000_000.0)
    je = await _pembalik(db, mko, ret.get("gl_part") or "")
    assert (jumlah(je, "1-1350"), jumlah(je, "1-1300")) == (-24_000_000.0, 24_000_000.0)
    assert (s["status"], s["material_value_open"]) == ("returned", 0.0)
    assert await wip_spk(db, mko) == 0.0
    assert (await rekon.rekonsiliasi(KSC))["wip"]["selisih"] == awal


async def test_I1_retur_sebagian_sesudah_kiriman_memakai_nilai_roll_yang_kembali(klien, kepala_admin, db, rantai):
    from services import makloon_rekon_service as rekon
    from services.makloon_order_service import return_cancelled_material
    awal = (await rekon.rekonsiliasi(KSC))["wip"]["selisih"]
    mko = await _batal_sesudah_kiriman(klien, kepala_admin, db, rantai)
    roll = await db.inventory_rolls.find_one({"bucket_ref.id": f"{mko}:1", "status": "subcon"}, {"_id": 0})
    with _filter_larik():
        await return_cancelled_material(mko, 1, reason="sebagian benang ditarik", actor_name="Uji G6fix I-1",
                                        partial=[{"roll_id": roll["id"], "qty": 300}])
    s = await langkah(db, mko)
    ret = s["material_returns"][0]
    assert (ret["qty"], ret["value"]) == (300.0, 12_000_000.0)
    assert s["material_value_open"] == 12_000_000.0 and s["status"] == "issued"
    assert await sisa_mitra(db, mko) == (300.0, 12_000_000.0)
    assert jumlah(await _pembalik(db, mko, ret["gl_part"]), "1-1350") == -12_000_000.0
    assert await wip_spk(db, mko) == 12_000_000.0
    assert (await rekon.rekonsiliasi(KSC))["wip"]["selisih"] == awal
    with _filter_larik():
        await return_cancelled_material(mko, 1, reason="sisa benang ditarik", actor_name="Uji G6fix I-1")
    s = await langkah(db, mko)
    assert s["material_returns"][1]["value"] == 12_000_000.0 and s["status"] == "returned"
    assert await wip_spk(db, mko) == 0.0
    assert (await rekon.rekonsiliasi(KSC))["wip"]["selisih"] == awal


async def test_I1_PK2_susut_sesudah_kiriman_nilai_dan_toleransi_dari_bahan_yang_masih_di_mitra(
        klien, kepala_admin, db, rantai):
    from services import makloon_loss_service as mls
    from services import makloon_rekon_service as rekon
    awal = (await rekon.rekonsiliasi(KSC))["wip"]["selisih"]
    mko = await _batal_sesudah_kiriman(klien, kepala_admin, db, rantai)
    await db.makloon_orders.update_one({"id": mko, "steps.seq": 1}, {"$set": {"steps.$.tolerance_pct": 10.0}})
    with _filter_larik():
        o = await mls.record_loss(mko, 1, roll_ids=None, reason="benang hilang di mitra",
                                  actor={"name": "Pencatat I-1", "id": "u_g6fix_i1_catat"})
    loss = o["steps"][0]["material_losses"][0]
    assert (loss["status"], loss["qty"], loss["within_qty"], loss["over_qty"]) == \
        ("pending_approval", 600.0, 100.0, 500.0)
    with _filter_larik():
        await mls.decide_loss(mko, 1, loss["id"], approve=True, note="disetujui uji I-1",
                              actor={"name": "Pemutus I-1", "id": "u_g6fix_i1_putus"}, settle="tagih_ganti")
    s = await langkah(db, mko)
    loss = s["material_losses"][0]
    assert (loss["status"], loss["value"], loss["expense_value"], loss["claim_value"]) == \
        ("posted", 24_000_000.0, 4_000_000.0, 20_000_000.0)
    je = await db.journal_entries.find_one({"id": loss["journal_id"]}, {"_id": 0})
    assert (jumlah(je, "1-1350"), jumlah(je, "1-1260")) == (-24_000_000.0, 20_000_000.0)
    assert (s["status"], s["material_value_open"]) == ("returned", 0.0)
    assert await wip_spk(db, mko) == 0.0
    assert (await rekon.rekonsiliasi(KSC))["wip"]["selisih"] == awal
