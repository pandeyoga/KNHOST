"""G6-B T7 (MK-2) — uji lintas fitur: satu SPK melewati SEMUA jalur baru sekaligus, lalu pembaca lain diperiksa.

PT `ent_ksc` dengan kiriman per kiriman (O9-4), susut di atas toleransi ke beban (O9-5), toleransi selisih faktur 1 %
(O9-2 b), akun selisih jasa & beban susut dipetakan. Kerangka MK-0 (`rantai`): benang 1.000 kg @ Rp 40.000, tenun
Rp 1.000/yd, perkiraan hasil difixture 5.000 yd.
  kiriman 2.000 yd (Rp 18.000.000) → akhir 2.500 yd (bahan sisa 24.000.000 + jasa 2.500.000 = Rp 26.500.000);
  total 4.500 yd (−10 % dari perkiraan, di atas toleransi 3 %) → klaim terbuka → "terima dengan catatan" → susut abnormal;
  faktur tagihan kiriman 2.010.000 (+0,5 %) → selisih ke nilai kain kiriman.
Invarian (bukan angka tunggal): rekonsiliasi MK-1 WIP & GR/IR tidak bergeser; Σ nilai roll hasil SPK = Σ debit bersih
1-1300 jurnal hasil/selisih/susut SPK itu; Perkiraan Hasil Jadi tidak menghitung kiriman dua kali.
"""
from __future__ import annotations

from contextlib import asynccontextmanager

import pytest

from test_G6B_T5_kiriman_sebagian import akhir, kiriman, langkah, mode, spk, wip_spk
from test_MK0_makloon_cepat import KSC, rantai  # noqa: F401

pytestmark = pytest.mark.anyio
ADMIN = {"name": "Uji G6-B T7", "id": "u_g6b_t7"}


@asynccontextmanager
async def pengaturan():
    from services import config_resolver as resolver
    from services import gl_mapping_service as glm
    nilai = {"makloon.susut_di_atas_toleransi": "ke_beban", "makloon.toleransi_selisih_faktur_pct": 1.0}
    for k, v in nilai.items():
        await resolver.set_value(k, v, scope_type="entity", scope_id=KSC, reason="uji G6-B T7", actor="uji")
    for k in ("makloon.selisih_harga_jasa", "makloon.beban_susut_abnormal"):
        await glm.set_mapping(k, KSC, "6-4000", "uji G6-B T7", ADMIN)
    try:
        async with mode("per_kiriman"):
            yield
    finally:
        for k in nilai:
            await resolver.clear_layer(k, scope_type="entity", scope_id=KSC, actor="uji", reason="pulihkan uji G6-B T7")
        for k in ("makloon.selisih_harga_jasa", "makloon.beban_susut_abnormal"):
            await glm.reset_mapping(k, KSC, "pulihkan uji G6-B T7", ADMIN)


async def nilai_roll(db, lots):
    ids = [x["roll_id"] for x in lots]
    tot = 0.0
    async for r in db.inventory_rolls.find({"$or": [{"id": {"$in": ids}}, {"root_roll_id": {"$in": ids}},
                                                    {"parent_roll_id": {"$in": ids}}]}, {"_id": 0}):
        tot += round(float(r.get("length_remaining") or 0) * float(r.get("unit_cost") or 0), 2)
    return round(tot, 2)


async def persediaan_jurnal(db, mko, bill_ids):
    sumber = {"subcon_receipt", "subcon_invoice_variance", "makloon_susut_abnormal"}
    tot = 0.0
    async for je in db.journal_entries.find({"status": {"$ne": "void"}, "source_type": {"$in": sorted(sumber)},
                                             "$or": [{"source_id": {"$regex": f"^{mko}"}},
                                                     {"source_id": {"$in": bill_ids}}]}, {"_id": 0}):
        tot += sum(float(ln.get("debit") or 0) - float(ln.get("credit") or 0) for ln in je["lines"]
                   if ln["account_code"] == "1-1300")
    return round(tot, 2)


async def test_G6B_T7_U1_satu_spk_semua_jalur(klien, kepala_admin, db, rantai):
    from services import makloon_claim_service as mclaim
    from services import makloon_rekon_service as rekon
    d = rantai
    awal = await rekon.rekonsiliasi(KSC)
    async with pengaturan():
        mko = await spk(klien, kepala_admin, db, d)
        await kiriman(db, d, mko, 2_000)
        s = (await akhir(db, mko, 2_500))["steps"][0]
        assert s["claim"]["status"] == "open" and s["actual_output_qty"] == 4_500.0
        k = s["partial_receipts"][0]
        r = await klien.post(f"/api/makloon-orders/{mko}/steps/1/service-invoice", headers=kepala_admin,
                             json={"supplier_invoice_no": "INV-T7-K1", "net_amount": 2_010_000, "bill_id": k["bill_id"]})
        assert r.status_code == 200 and r.json()["selisih"] == 10_000.0, r.text
        r = await klien.post(f"/api/makloon-orders/{mko}/steps/1/service-invoice", headers=kepala_admin,
                             json={"supplier_invoice_no": "INV-T7-AKHIR", "net_amount": 2_500_000})
        assert r.status_code == 200, r.text
        await mclaim.propose_claim(mko, 1, action="terima_catatan", reason="mitra tetap dipakai", actor="Staf T7")
        await mclaim.approve_claim(mko, 1, actor="Manajer T7")
    s = await langkah(db, mko)
    sa = s["claim"]["effect"]["susut_abnormal"]
    # Susut abnormal: wajar 5.000 × 97 % = 4.850; abnormal 350 yd; nilai = 44.500.000 × 350 ÷ 4.850 = 3.211.340,21.
    assert (sa["perlakuan"], sa["abnormal_qty"], sa["value"]) == ("ke_beban", 350.0, 3_211_340.21)
    assert s["gl_status"] == "posted" and await wip_spk(db, mko) == 0.0
    bills = [b["id"] async for b in db.vendor_bills.find({"makloon_order_id": mko}, {"_id": 0, "id": 1})]
    assert await nilai_roll(db, s["lots"]) == await persediaan_jurnal(db, mko, bills)
    akhir_rk = await rekon.rekonsiliasi(KSC)
    assert akhir_rk["wip"]["selisih"] == awal["wip"]["selisih"]
    assert akhir_rk["gr_ir"]["selisih_makloon"] == awal["gr_ir"]["selisih_makloon"]


async def test_G6B_T7_U2_perkiraan_hasil_jadi_tidak_menghitung_kiriman_dua_kali(klien, kepala_admin, db, rantai):
    """Perkiraan Hasil Jadi (G5-D) artikel jadi: greige SPK masuk "di mitra / SPK berjalan" (qty akan datang) dan stok
    greige masuk "stok". Sesudah kiriman per kiriman 2.000 yd: qty akan datang SPK turun 2.000 (5.000 → 3.000) dan stok
    greige naik 2.000 bila roll kiriman tersedia (tanpa karantina) — jumlah greige setara tidak bertambah."""
    from services.makloon_perkiraan_service import perkiraan_jadi
    d = rantai

    def greige(p, sumber):
        return round(sum(b["qty"] for b in p["sumber"][sumber] if b.get("product_id") == d["g"]
                         and (sumber != "di_mitra" or b.get("doc_id") == mko)), 2)

    async with mode("per_kiriman"):
        mko = await spk(klien, kepala_admin, db, d)
        sebelum = await perkiraan_jadi(d["v"], entity_id=KSC)
        await kiriman(db, d, mko, 2_000)
    sesudah = await perkiraan_jadi(d["v"], entity_id=KSC)
    assert greige(sebelum, "di_mitra") == 5_000.0 and greige(sesudah, "di_mitra") == 3_000.0
    roll = await db.inventory_rolls.find_one({"id": (await langkah(db, mko))["partial_receipts"][0]["lots"][0]["roll_id"]},
                                             {"_id": 0, "status": 1})
    naik = 2_000.0 if roll["status"] == "available" else 0.0
    assert round(greige(sesudah, "stok") - greige(sebelum, "stok"), 2) == naik
