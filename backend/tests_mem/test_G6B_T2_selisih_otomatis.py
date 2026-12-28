"""G6-B T2 (MK-2; laporan 15 N9-02, usulan §2.5-2; keputusan O9-2 "(b), dengan toleransi otomatis per PT") — faktur mitra
makloon yang nilai jasanya berbeda dari nilai yang diterima, DALAM toleransi PT, dicocokkan langsung:
  * jurnal faktur lama tetap (Dr GR/IR sebesar nilai diterima + Dr PPN / Cr Hutang);
  * jurnal selisih: bagian roll hasil yang masih di stok → 1-1300 (biaya roll naik/turun), yang diteruskan ke mitra →
    1-1350, yang sudah keluar → akun pemetaan `makloon.selisih_harga_jasa` (tanpa bawaan, H4) / Cr (Dr) Hutang 2-1100.

Fixture (pola MP-T4b): langkah diterima, roll A 100 yd di gudang, roll B 100 yd terkirim ke pelanggan, biaya 30.000/yd;
tagihan jasa menunggu faktur 2.000.000 (jurnal terima Dr 1-1350 / Cr 2-1150 2.000.000 sudah terbit). PT ber-toleransi 1 %.
Hitungan tangan U1: faktur 2.010.000 → selisih +10.000 (0,5 % ≤ 1 %) → tarif 10.000 ÷ 200 yd = 50/yd; roll A 100 yd →
+5.000 (biaya 30.050); roll B sudah keluar → 5.000 ke akun selisih. Hutang = 2.010.000 + PPN 221.100 = 2.231.100.
"""
import uuid
from contextlib import asynccontextmanager

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"
ADMIN = {"name": "Uji G6-B T2", "id": "u_g6b_t2"}
AKUN = "6-4000"


def uid(awalan: str) -> str:
    return f"{awalan}_g6bt2_{uuid.uuid4().hex[:8]}"


def baris(je):
    out = {}
    for ln in je["lines"]:
        d, c = out.get(ln["account_code"], (0.0, 0.0))
        out[ln["account_code"]] = (round(d + float(ln.get("debit") or 0), 2), round(c + float(ln.get("credit") or 0), 2))
    return out


async def jurnal(db, st, sid):
    return await db.journal_entries.find_one({"source_type": st, "source_id": sid, "status": {"$ne": "void"}},
                                             {"_id": 0})


@asynccontextmanager
async def toleransi(pct, *, effective_from=""):
    from services import config_resolver as resolver
    await resolver.set_value("makloon.toleransi_selisih_faktur_pct", pct, scope_type="entity", scope_id=KSC,
                             reason="uji G6-B T2 toleransi", actor="uji", effective_from=effective_from)
    try:
        yield
    finally:
        await resolver.clear_layer("makloon.toleransi_selisih_faktur_pct", scope_type="entity", scope_id=KSC,
                                   actor="uji", reason="pulihkan uji G6-B T2")


@asynccontextmanager
async def terpetakan():
    from services import gl_mapping_service as glm
    await glm.set_mapping("makloon.selisih_harga_jasa", KSC, AKUN, "uji G6-B T2", ADMIN)
    try:
        yield
    finally:
        await glm.reset_mapping("makloon.selisih_harga_jasa", KSC, "pulihkan uji G6-B T2", ADMIN)


async def spk(db, *, a="available", b="delivered"):
    from services import gl_service as gl
    await gl.seed_default_coa()
    mko, bill, ra, rb = uid("mko"), uid("vb"), uid("rollA"), uid("rollB")
    await db.vendor_bills.insert_one({"id": bill, "bill_number": f"VBM-{bill[-5:]}", "bill_type": "makloon_service",
                                      "entity_id": KSC, "status": "awaiting_invoice", "ap_mode": "saat_faktur",
                                      "net_amount": 2_000_000.0, "grand_total": 2_000_000.0, "ppn_amount": 0.0,
                                      "amount_paid": 0.0, "makloon_order_id": mko, "makloon_id": "mk_t2",
                                      "supplier_id": "mk_t2", "supplier_name": "Pencelup T2", "step_seq": 1,
                                      "created_at": now_iso()})
    for rid, st in ((ra, a), (rb, b)):
        sisa = 0.0 if st == "delivered" else 100.0
        await db.inventory_rolls.insert_one({"id": rid, "roll_no": rid[-6:], "product_id": "p_out_t2", "status": st,
                                             "length_initial": 100.0, "length_remaining": sisa, "unit_cost": 30_000.0,
                                             "base_unit_cost": 30_000.0, "unit": "yard", "owner_entity_id": KSC,
                                             "warehouse_id": "wh_t2", "bucket_ref": {"id": f"{mko}:2"}})
    # Nilai langkah: bahan 4.000.000 + jasa 2.000.000 = hasil 6.000.000 (200 yd × 30.000) → WIP SPK 0 sesudah terima.
    step = {"seq": 1, "status": "received", "makloon_id": "mk_t2", "makloon_name": "Pencelup T2", "output_unit": "yard",
            "service_bill_id": bill, "service_invoice_status": "menunggu_faktur", "material_value": 4_000_000.0,
            "output_value": 6_000_000.0, "byproduct_value": 0.0,
            "lots": [{"roll_id": ra, "length": 100.0}, {"roll_id": rb, "length": 100.0}]}
    await db.makloon_orders.insert_one({"id": mko, "mko_number": f"KSC/MKO-{mko[-5:]}", "entity_id": KSC,
                                        "status": "completed", "steps": [step], "timeline": [], "created_at": now_iso()})
    from services import posting_registry as preg   # jurnal kirim, jasa diterima (GR/IR), terima — sebelum faktur
    jr = await preg.durable_makloon_step(await db.makloon_orders.find_one({"id": mko}, {"_id": 0}), 1)
    assert jr["gl_status"] == "posted", jr
    return mko, bill, ra, rb


async def cocokkan(klien, h, mko, net, ppn=0.0, **lain):
    return await klien.post(f"/api/makloon-orders/{mko}/steps/1/service-invoice", headers=h,
                            json={"supplier_invoice_no": f"INV-{mko[-5:]}", "net_amount": net, "ppn_amount": ppn,
                                  **lain})


async def biaya(db, rid):
    return round(float((await db.inventory_rolls.find_one({"id": rid}, {"_id": 0}))["unit_cost"]), 4)


async def test_G6B_T2_U1_lebih_mahal_dalam_toleransi(klien, kepala_admin, db):
    mko, bill, ra, rb = await spk(db)
    async with toleransi(1.0), terpetakan():
        r = await cocokkan(klien, kepala_admin, mko, 2_010_000, 221_100)
    assert r.status_code == 200, r.text
    assert r.json()["selisih"] == 10_000.0 and r.json()["grand_total"] == 2_231_100.0
    vb = await db.vendor_bills.find_one({"id": bill}, {"_id": 0})
    assert (vb["status"], vb["grand_total"], vb["net_amount"]) == ("posted", 2_231_100.0, 2_000_000.0)
    iv = vb["invoice_variance"]
    assert (iv["amount"], iv["path"], iv["tolerance_pct"], iv["invoice_net_amount"]) == (10_000.0, "otomatis", 1.0,
                                                                                          2_010_000.0)
    assert baris(await jurnal(db, "subcon_service_invoice", bill)) == {
        "2-1150": (2_000_000.0, 0.0), "1-1500": (221_100.0, 0.0), "2-1100": (0.0, 2_221_100.0)}
    assert baris(await jurnal(db, "subcon_invoice_variance", bill)) == {
        "1-1300": (5_000.0, 0.0), AKUN: (5_000.0, 0.0), "2-1100": (0.0, 10_000.0)}
    assert (await biaya(db, ra), await biaya(db, rb)) == (30_050.0, 30_000.0)
    st = (await db.makloon_orders.find_one({"id": mko}, {"_id": 0}))["steps"][0]
    assert st["service_invoice_status"] == "cocok" and st["gl_status"] == "posted"


async def test_G6B_T2_U2_akun_kosong_bagian_terjual_ditolak_tanpa_tulisan(klien, kepala_admin, db):
    mko, bill, ra, rb = await spk(db)
    async with toleransi(1.0):
        r = await cocokkan(klien, kepala_admin, mko, 2_010_000)
    assert r.status_code == 409 and "belum dipetakan" in r.json()["detail"], r.text
    vb = await db.vendor_bills.find_one({"id": bill}, {"_id": 0})
    assert vb["status"] == "awaiting_invoice" and "invoice_variance" not in vb
    assert await jurnal(db, "subcon_service_invoice", bill) is None
    assert await jurnal(db, "subcon_invoice_variance", bill) is None
    assert await biaya(db, ra) == 30_000.0


async def test_G6B_T2_U3_akun_kosong_semua_masih_di_stok_boleh(klien, kepala_admin, db):
    mko, bill, ra, rb = await spk(db, b="available")
    async with toleransi(1.0):
        r = await cocokkan(klien, kepala_admin, mko, 2_010_000)
    assert r.status_code == 200, r.text
    assert baris(await jurnal(db, "subcon_invoice_variance", bill)) == {"1-1300": (10_000.0, 0.0),
                                                                        "2-1100": (0.0, 10_000.0)}
    assert (await biaya(db, ra), await biaya(db, rb)) == (30_050.0, 30_050.0)


async def test_G6B_T2_U4_roll_diteruskan_ke_mitra_ke_wip_rekon_tetap(klien, kepala_admin, db):
    from services import makloon_rekon_service as rekon
    mko, bill, ra, rb = await spk(db, a="subcon")
    awal = (await rekon.rekonsiliasi(KSC))["wip"]["selisih"]
    async with toleransi(1.0), terpetakan():
        r = await cocokkan(klien, kepala_admin, mko, 2_010_000)
    assert r.status_code == 200, r.text
    assert baris(await jurnal(db, "subcon_invoice_variance", bill)) == {
        "1-1350": (5_000.0, 0.0), AKUN: (5_000.0, 0.0), "2-1100": (0.0, 10_000.0)}
    assert (await rekon.rekonsiliasi(KSC))["wip"]["selisih"] == awal


async def test_G6B_T2_U5_lebih_murah_biaya_turun(klien, kepala_admin, db):
    mko, bill, ra, rb = await spk(db)
    async with toleransi(1.0), terpetakan():
        r = await cocokkan(klien, kepala_admin, mko, 1_990_000)
    assert r.status_code == 200, r.text
    assert baris(await jurnal(db, "subcon_invoice_variance", bill)) == {
        "2-1100": (10_000.0, 0.0), "1-1300": (0.0, 5_000.0), AKUN: (0.0, 5_000.0)}
    assert await biaya(db, ra) == 29_950.0
    assert (await db.vendor_bills.find_one({"id": bill}, {"_id": 0}))["grand_total"] == 1_990_000.0


async def test_G6B_T2_U6_toleransi_bertanggal_pada_tanggal_faktur(klien, kepala_admin, db):
    """Toleransi 5 % baru berlaku besok → faktur bertanggal hari ini dinilai dengan 0 % → di atas toleransi (400). Selisihnya Rp 60.000:
    di atas "selisih kecil yang diabaikan" (Rp 50.000), yang sejak PP-12 berlaku sama untuk tagihan barang dan jasa."""
    from datetime import timedelta

    from services.book_date import tanggal_buku
    import datetime as _dt
    besok = (_dt.date.fromisoformat(tanggal_buku()) + timedelta(days=1)).isoformat()
    mko, bill, *_ = await spk(db)
    async with toleransi(5.0, effective_from=besok), terpetakan():
        r = await cocokkan(klien, kepala_admin, mko, 2_060_000, invoice_date=tanggal_buku())
    assert r.status_code == 400 and "di atas toleransi" in r.json()["detail"], r.text
    assert (await db.vendor_bills.find_one({"id": bill}, {"_id": 0}))["status"] == "awaiting_invoice"


async def test_G6B_T2_U7_jurnal_selisih_gagal_lalu_ulang_tepat_sekali(klien, kepala_admin, db, paksa_jurnal_gagal):
    from services import posting_registry as preg
    mko, bill, ra, rb = await spk(db)
    async with toleransi(1.0), terpetakan():
        async with paksa_jurnal_gagal("sisip", source_type="subcon_invoice_variance"):
            r = await cocokkan(klien, kepala_admin, mko, 2_010_000)
        assert r.status_code == 200 and r.json()["gl_status"] == "failed", r.text
        assert (await db.vendor_bills.find_one({"id": bill}, {"_id": 0}))["status"] == "posted"
        o = await db.makloon_orders.find_one({"id": mko}, {"_id": 0})
        assert o["steps"][0]["gl_status"] == "failed"
        await preg.durable_makloon_step(o, 1, raise_on_fail=True)
        await preg.durable_makloon_step(await db.makloon_orders.find_one({"id": mko}, {"_id": 0}), 1)
    n = await db.journal_entries.count_documents({"source_type": "subcon_invoice_variance", "source_id": bill,
                                                  "status": {"$ne": "void"}})
    assert n == 1 and await biaya(db, ra) == 30_050.0
    assert (await db.makloon_orders.find_one({"id": mko}, {"_id": 0}))["steps"][0]["gl_status"] == "posted"


async def test_G6B_T2_U8_grir_spk_dan_rekon_grir_tidak_bergeser(klien, kepala_admin, db):
    from services import makloon_rekon_service as rekon
    mko, bill, *_ = await spk(db)
    awal = (await rekon.rekonsiliasi(KSC))["gr_ir"]["selisih_makloon"]
    async with toleransi(1.0), terpetakan():
        r = await cocokkan(klien, kepala_admin, mko, 2_010_000)
    assert r.status_code == 200, r.text
    assert (await rekon.rekonsiliasi(KSC))["gr_ir"]["selisih_makloon"] == awal
    from services.vendor_bill_service import MKO_KEY, grir_by_po
    g = (await grir_by_po(KSC)).get(f"{MKO_KEY}{mko}") or {}
    assert round(float(g.get("balance") or 0), 2) == 0.0


async def test_G6B_T2_U9_sisa_hutang_untuk_potongan_uang_muka(klien, kepala_admin, db):
    """Uang muka mitra (G5-B) dipotong dari sisa tagihan (`bill_financials`) — kini memuat selisih."""
    from services.vendor_bill_service import bill_financials
    mko, bill, *_ = await spk(db)
    async with toleransi(1.0), terpetakan():
        r = await cocokkan(klien, kepala_admin, mko, 2_010_000, 221_100)
    assert r.status_code == 200, r.text
    vb = await db.vendor_bills.find_one({"id": bill}, {"_id": 0})
    assert bill_financials(vb)["outstanding"] == 2_231_100.0


async def test_G6B_T2_U10_selisih_pembulatan_rp1_seperti_dulu(klien, kepala_admin, db):
    """Selisih ≤ Rp 1 (toleransi 0 bawaan) tetap dicocokkan pada nilai diterima, tanpa jurnal selisih."""
    mko, bill, ra, _ = await spk(db)
    r = await cocokkan(klien, kepala_admin, mko, 2_000_000.6)
    assert r.status_code == 200, r.text
    vb = await db.vendor_bills.find_one({"id": bill}, {"_id": 0})
    assert vb["grand_total"] == 2_000_000.0 and not vb.get("invoice_variance")
    assert await jurnal(db, "subcon_invoice_variance", bill) is None and await biaya(db, ra) == 30_000.0


async def test_G6B_T2_U11_pembulatan_sen_tidak_jadi_bagian_keluar(db):
    """Tinjauan ulang G6-B R2 (probe RR2): semua roll masih di gudang dengan panjang/biaya pecahan → pembulatan sen per roll
    tidak boleh muncul sebagai `out_amount` (bagian 'sudah keluar' palsu yang akan diposting ke akun selisih/HPP); sisa
    sen masuk porsi persediaan, jumlah porsi = nilai yang dibagi."""
    import random

    from services import makloon_ap_service as ap
    rnd = random.Random(7)
    salah = []
    for t in range(60):
        lots = []
        for _ in range(rnd.randint(2, 6)):
            rid = f"roll_u11_{uuid.uuid4().hex[:8]}"
            ln = round(rnd.uniform(20, 900), 2)
            uc = round(rnd.uniform(5_000, 60_000), 6)
            await db.inventory_rolls.insert_one({"id": rid, "status": "available", "length_initial": ln,
                                                 "length_remaining": ln, "unit_cost": uc, "base_unit_cost": uc,
                                                 "product_id": "p_u11", "owner_entity_id": KSC})
            lots.append({"roll_id": rid})
        for nilai, naik in ((100.0, True), (123_456.78, True), (98_765.43, False)):
            sp = await ap.bagi_nilai(lots, nilai, naik=naik)
            if float(sp["out_amount"]) > 0.005 or round(sp["inventory_amount"] + sp["wip_amount"], 2) != nilai:
                salah.append((t, nilai, naik, sp["inventory_amount"], sp["out_amount"]))
    assert salah == []


async def test_G6B_T2_U12_bagian_keluar_nyata_tetap_terbaca(db):
    """Roll 100 yd dipotong: 33,33 yd masih di gudang, potongan 66,67 yd sudah terkirim; roll kedua 50 yd di mitra
    berikut. Nilai 1.500.000 dibagi per panjang awal (150 yd → 10.000/yd): gudang 333.300, mitra 500.000, keluar 666.700
    — perbaikan pembulatan tidak menelan bagian yang benar-benar keluar."""
    from services import makloon_ap_service as ap
    a, b, c = (f"roll_u12_{x}_{uuid.uuid4().hex[:6]}" for x in "abc")
    await db.inventory_rolls.insert_many([
        {"id": a, "status": "available", "length_initial": 100.0, "length_remaining": 33.33, "unit_cost": 20_000.0},
        {"id": b, "status": "delivered", "length_initial": 66.67, "length_remaining": 0.0, "unit_cost": 20_000.0,
         "root_roll_id": a, "parent_roll_id": a},
        {"id": c, "status": "subcon", "length_initial": 50.0, "length_remaining": 50.0, "unit_cost": 20_000.0}])
    sp = await ap.bagi_nilai([{"roll_id": a}, {"roll_id": c}], 1_500_000, naik=True)
    assert (sp["inventory_amount"], sp["wip_amount"], sp["out_amount"]) == (333_300.0, 500_000.0, 666_700.0)
