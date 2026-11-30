"""Tinjauan akhir G6 kursi makloon M-3 — tutup langkah kiriman per kiriman (G6-B R1): nilai penutup menaikkan biaya roll
kiriman SEGERA sesudah tulisan akhir langkah (pola selisih faktur & susut abnormal), bukan hanya di dalam resep jurnal.
Dulu bila jurnal yang lebih dulu di resep gagal (jasa tagihan akhir), biaya roll tertunda sampai Ulang: roll yang terjual
di sela memakai biaya lama, sedangkan jurnal tutup kemudian men-debit 1-1300 penuh (`stok_cocok` bergeser). Nominal baris
Posting Gagal langkah tutup = nilai hasil yang dijurnal di penerimaan akhir + nilai penutup (dulu Rp 0).

Kerangka G6-B T5 U20: kontrak per lot Rp 3.000.000; kiriman 4.000 yd (f 0,8 → bahan 32 jt, roll 8.000/yd). Tutup: sisa
bahan 8 jt + jasa lot 3 jt = Rp 11.000.000 → roll kiriman 8.000 + 11.000.000 ÷ 4.000 = 10.750/yd.
"""
from __future__ import annotations

import uuid

import pytest

from test_G6B_T5_kiriman_sebagian import jurnal, jumlah, kiriman, langkah, mode, spk, wip_spk  # noqa: F401
from test_MK0_makloon_cepat import KSC, _filter_larik, rantai  # noqa: F401

pytestmark = pytest.mark.anyio


async def test_M3_tutup_biaya_roll_segera_walau_jurnal_jasa_gagal_lalu_ulang_tepat_sekali(
        klien, kepala_admin, db, rantai, paksa_jurnal_gagal):
    from services import posting_registry as preg
    from services.makloon_order_service import tutup_langkah_kiriman
    d = rantai
    k = f"klot_m3_{uuid.uuid4().hex[:6]}"
    await db.supplier_contracts.insert_one({
        "id": k, "contract_number": f"KSC/SCT-M3-{k[-4:]}", "contract_type": "makloon", "partner_kind": "makloon",
        "partner_id": d["mA"], "process_type": "tenun", "tariff_basis": "lot", "tariff_rate": 3_000_000,
        "shrinkage_pct": 3, "status": "active", "entity_id": KSC, "tariff_qty_source": "output"})
    async with mode("per_kiriman"):
        mko = await spk(klien, kepala_admin, db, d, kontrak=k)
        await kiriman(db, d, mko, 4_000)
        kroll = (await langkah(db, mko))["partial_receipts"][0]["lots"][0]["roll_id"]
        async with paksa_jurnal_gagal("sisip", source_type="subcon_service"):
            with _filter_larik():
                await tutup_langkah_kiriman(mko, 1, actor_name="Uji G6fix M-3")
    o = await db.makloon_orders.find_one({"id": mko}, {"_id": 0})
    s = o["steps"][0]
    assert (s["status"], s["gl_status"], s["tutup_kiriman"]["nilai"]) == ("received", "failed", 11_000_000.0)
    assert await jurnal(db, "subcon_tutup_kiriman", f"{mko}:1") is None
    roll = await db.inventory_rolls.find_one({"id": kroll}, {"_id": 0})
    assert round(roll["unit_cost"], 2) == 10_750.0          # efek roll sudah diterapkan walau jurnal tertunda
    baris = preg.rows_of("makloon_step", o)
    assert [(b["id"], b["amount"]) for b in baris] == [(f"{mko}:1", 11_000_000.0)]
    # Ulang dari Posting Gagal: jurnal yang kurang terbit tepat sekali, biaya roll tidak dinaikkan dua kali.
    await preg.durable_makloon_step(o, 1, raise_on_fail=True)
    await preg.durable_makloon_step(await db.makloon_orders.find_one({"id": mko}, {"_id": 0}), 1)
    je = await jurnal(db, "subcon_tutup_kiriman", f"{mko}:1")
    assert jumlah(je, "1-1300") == 11_000_000.0
    assert await db.journal_entries.count_documents({"source_type": "subcon_tutup_kiriman", "source_id": f"{mko}:1",
                                                     "status": {"$ne": "void"}}) == 1
    assert round((await db.inventory_rolls.find_one({"id": kroll}, {"_id": 0}))["unit_cost"], 2) == 10_750.0
    assert (await langkah(db, mko))["gl_status"] == "posted" and await wip_spk(db, mko) == 0.0
