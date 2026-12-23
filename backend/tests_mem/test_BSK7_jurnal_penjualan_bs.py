"""BSK Task 7 (spec `docs/superpowers/specs/2026-12-16-bs-kiloan-design.md` §8, §10; keputusan pemilik 2; perancang R10)
— Penjualan BS ke akun terpisah lewat pemetaan (`penjualan.pendapatan_bs`, bawaan 4-1100); pembaca pendapatan penjualan
(INV-KM-1 insentif, pencocokan profitabilitas, faktur pajak per surat jalan) membaca kedua akun.

Alur:
  U1–U3  Pesanan BS lewat API (`POST /api/sales-orders`, pola `test_BSK6_U2`) di PT non-PKP `ent_kanda`; verifikasi &
         persetujuan = fixture; konfirmasi + ambil (`scan-pick`) lewat API; kirim =
         `shipment_service.dispatch_order_batch` (jurnal lewat `post_durable` → `gl_service.post_order_revenue_and_cogs`).
         Pembantu: `pembantu_bsk.pesanan_bs_api`, `ambil_kirim`.
  U4–U8  Pesanan & surat jalan DISISIP (pola `test_KMT1_data_insentif` / `test_TXT2_pemicu_faktur`), jurnal lewat
         `gl_service.post_order_revenue_and_cogs` (fungsi yang dipanggil tombol kirim).

Hitungan tangan:
  U1  karung 25,5 + 30 kg = 55,5 kg × Rp 4.000 = Rp 222.000, tanpa PPN. Satu surat jalan → Dr 1-1200 222.000 /
      Cr 4-1100 222.000; karung bernilai 0 → HPP 0 → tanpa jurnal `shipment_cogs` (F12); karung terkirim tidak tampil di
      laporan roll berbiaya 0.
  U2  SJ-1 25,5 kg: 222.000 × 25,5 / 55,5 = 102.000. SJ-2 30 kg (penutup, pesanan `shipped`): 222.000 − 102.000 =
      120.000. Σ Cr 4-1100 = 222.000.
  U3  seperti U2; sesudah SJ-1 pemetaan PT `penjualan.pendapatan_bs` → 4-1150. SJ-2 = 222.000 − 102.000 (dibaca dari
      4-1100 lewat `known_codes`) = 120.000 ke 4-1150. Σ (4-1100 + 4-1150) = 222.000.
  U4  pesanan reguler lama memegang roll BS 40 yd × Rp 30.000 = 1.200.000: SJ-1 15 yd = 1.200.000 × 15/40 = 450.000;
      SJ-2 25 yd (penutup) = 1.200.000 − 450.000 = 750.000. Cr 4-1000, baris pendapatan persis baris lama; tanpa 4-1100.
  U5  Pesanan BS tunai tanpa surat jalan 55,5 × 4.000 = 222.000 → jurnal per pesanan Dr 1-1100 / Cr 4-1100 222.000.
  U6  November `ent_kanda`: Pesanan BS 222.000 (karung bernilai 0) + reguler 10 yd × 30.000 = 300.000 (roll
      Rp 20.000/yd). INV-KM-1: fakta 222.000 + 300.000 = 522.000 = buku (Cr 4-1100 222.000 + Cr 4-1000 300.000) → selisih 0.
  U7  data U6. Laba-Rugi: pendapatan 522.000 − HPP 10 × 20.000 = 200.000 → laba kotor 322.000 = marjin layar
      (222.000 − 0) + (300.000 − 200.000) = 322.000. "Pendapatan lain" 0 (tanpa perbaikan: 222.000, karena 4-1100 bukan
      akun penjualan) dan selisih belum dijelaskan 0.
  U8  PT PKP `ent_ksc` (12 % × DPP 11/12 = efektif 11 %): Pesanan BS dan pesanan reguler masing-masing 55,5 kg × 4.000 =
      222.000; PPN 222.000 × 11 % = 24.420. Satu surat jalan penuh → draf faktur per surat jalan: harga jual 222.000
      (Σ kredit 4-1100 / 4-1000), DPP 222.000 × 11/12 = 203.500, PPN 24.420, total 246.420 — sama untuk keduanya.

    python -m pytest backend/tests_mem/test_BSK7_jurnal_penjualan_bs.py -n 0 -q
"""
from __future__ import annotations

import itertools
from typing import Any, Dict, Iterable, List, Tuple

import pytest

from core_utils import now_iso
from pembantu_bsk import (ambil_kirim, harga_pt, jenis_campur, karung, pelanggan_bs, pesanan_bs_api, produk, roll,
                          uid)

pytestmark = pytest.mark.anyio

KANDA, KSC = "ent_kanda", "ent_ksc"
PIUTANG, KAS, PDPT, PDPT_BS, PPN_OUT = "1-1200", "1-1100", "4-1000", "4-1100", "2-1200"
KUNCI_BS = "penjualan.pendapatan_bs"
AKTOR = {"id": "usr_uji_bsk7", "name": "Uji BSK7"}
_n = itertools.count(1)


@pytest.fixture(scope="module")
async def siap(db, kepala_admin):
    campur = await jenis_campur()
    for ent in (KANDA, KSC):
        await harga_pt(db, ent, campur, 4_000.0)                    # Daftar Harga PT: Campur Rp 4.000/kg
    return {"h": {**kepala_admin, "X-Entity-Id": KANDA}, "campur": campur, "cus": await pelanggan_bs(db, KANDA)}


async def _jurnal(db, source_type: str, **saring: Any) -> List[Dict[str, Any]]:
    return await db.journal_entries.find({"source_type": source_type, "status": {"$ne": "void"}, **saring},
                                         {"_id": 0}).sort("created_at", 1).to_list(None)


def _baris(je: Dict[str, Any]) -> List[Tuple[str, float, float]]:
    return [(ln["account_code"], ln["debit"], ln["credit"]) for ln in je["lines"]]


def _kredit(jes: Iterable[Dict[str, Any]], kode: set) -> float:
    return round(sum(ln["credit"] - ln["debit"] for je in jes for ln in je["lines"] if ln["account_code"] in kode), 2)


async def _sisip_pesanan(db, ent: str, cus: Dict[str, Any], pid: str, qty: float, harga: float, *, unit: str,
                         status: str, tanggal: str, bs: bool = False, **lain: Any) -> Dict[str, Any]:
    """Fixture pesanan satu baris tanpa PPN (Pesanan BS: `quality_class "bs"` di pesanan dan barisnya)."""
    total = round(qty * harga, 2)
    item = {"product_id": pid, "sku": f"SKU-{pid}", "product_name": "Barang Uji BSK7", "quantity": qty,
            "base_quantity": qty, "unit": unit, "base_unit": unit, "price": harga, "subtotal": total,
            "line_total": total, **({"quality_class": "bs"} if bs else {})}
    so = {"id": uid("so"), "number": f"SO/BSK7/{next(_n):03d}", "entity_id": ent, "customer_id": cus["id"],
          "customer_name": cus["name"], "status": status, "payment_term_code": "NET30", "items": [item],
          "subtotal": total, "total_amount": total, "net_subtotal": total, "grand_total": total, "ppn_amount": 0.0,
          "payments": [], "paid_total": 0.0, "payment_status": "unpaid", "created_at": tanggal, "updated_at": tanggal,
          **({"quality_class": "bs"} if bs else {}), **lain}
    await db.sales_orders.insert_one(dict(so))
    return so


async def _sisip_sj(db, so: Dict[str, Any], qty: float, rolls: List[Tuple[Dict[str, Any], float, float]],
                    tanggal: str) -> Dict[str, Any]:
    """Fixture surat jalan `qty` dengan potret roll [(roll, panjang, biaya per satuan)]."""
    it = so["items"][0]
    shp = {"id": uid("shp"), "shipment_no": f"SJ/BSK7/{next(_n):03d}", "entity_id": so["entity_id"],
           "order_id": so["id"], "order_number": so["number"], "product_id": it["product_id"],
           "product_name": it["product_name"], "sku": it["sku"], "qty": qty, "unit": it["unit"],
           "rolls": [{"roll_id": r["id"], "lot": r.get("lot", ""), "length": p, "unit": it["unit"], "unit_cost": uc,
                      "extended_cost": round(uc * p, 2)} for r, p, uc in rolls],
           "status": "dispatched", "created_at": tanggal, "gl_status": "pending"}
    await db.shipments.insert_one(dict(shp))
    return shp


# ═══ U1–U3 — Pesanan BS lewat API sampai surat jalan ═════════════════════════════════════════════════════════════════
async def test_BSK7_U1_surat_jalan_bs(klien, db, siap):
    from services import gl_service as gl
    krg = await karung(db, KANDA)                                    # 25,5 + 30 kg, nilai 0
    so = await pesanan_bs_api(klien, siap["h"], db, KANDA, siap["cus"], krg)
    assert (so["quality_class"], so["grand_total"], float(so.get("ppn_amount") or 0)) == ("bs", 222_000, 0.0)
    muatan = await ambil_kirim(klien, siap["h"], db, so["id"], krg)
    (shp,) = muatan["shipments"]
    assert shp["gl_status"] == "posted", shp
    assert (await db.sales_orders.find_one({"id": so["id"]}, {"_id": 0}))["status"] == "shipped"
    (je,) = await _jurnal(db, "shipment_revenue", **{"ref.order_id": so["id"]})
    assert _baris(je) == [(PIUTANG, 222_000.0, 0.0), (PDPT_BS, 0.0, 222_000.0)]
    pdpt = next(ln for ln in je["lines"] if ln["account_code"] == PDPT_BS)
    assert (pdpt["mapping_key"], pdpt["account_name"]) == (KUNCI_BS, "Penjualan BS"), pdpt
    assert await _jurnal(db, "shipment_cogs", **{"ref.order_id": so["id"]}) == []     # HPP 0 → tanpa jurnal (F12)
    # laporan roll berbiaya 0 (IV-07): karung terkirim sengaja bernilai 0 (`bs_nilai`) → tidak tampil
    z = await gl.zero_cost_rolls([KANDA], page_size=200)
    nomor = {k["roll_no"] for k in krg}
    assert not nomor & {x["roll_no"] for x in z["shipped"]["items"]}, z["shipped"]
    assert not nomor & {x["roll_no"] for x in z["in_stock"]["items"]}


async def test_BSK7_U2_dua_surat_jalan(klien, db, siap):
    h = siap["h"]
    krg = await karung(db, KANDA)                                    # 25,5 + 30 kg
    so = await pesanan_bs_api(klien, h, db, KANDA, siap["cus"], krg)
    await ambil_kirim(klien, h, db, so["id"], krg[:1])               # SJ-1 25,5 kg
    assert (await db.sales_orders.find_one({"id": so["id"]}, {"_id": 0}))["status"] == "partially_shipped"
    await ambil_kirim(klien, h, db, so["id"], krg[1:])               # SJ-2 30 kg — penutup
    assert (await db.sales_orders.find_one({"id": so["id"]}, {"_id": 0}))["status"] == "shipped"
    jes = await _jurnal(db, "shipment_revenue", **{"ref.order_id": so["id"]})
    assert [_baris(je) for je in jes] == [[(PIUTANG, 102_000.0, 0.0), (PDPT_BS, 0.0, 102_000.0)],
                                          [(PIUTANG, 120_000.0, 0.0), (PDPT_BS, 0.0, 120_000.0)]]
    assert (_kredit(jes, {PDPT_BS}), _kredit(jes, {PDPT})) == (222_000.0, 0.0)
    assert await _jurnal(db, "shipment_cogs", **{"ref.order_id": so["id"]}) == []


async def test_BSK7_U3_pemetaan_pt(klien, db, siap):
    from services import gl_mapping_service as glm
    from services import gl_service as gl
    h = siap["h"]
    await db.gl_accounts.insert_one({
        "id": uid("gla"), "code": "4-1150", "name": "Penjualan BS Kanda", "type": "income", "normal_balance": "credit",
        "parent_code": "4-0000", "is_postable": True, "is_active": True, "system": False, "currency": "IDR",
        "description": "", "entity_id": KANDA, "created_at": now_iso(), "updated_at": now_iso()})
    krg = await karung(db, KANDA)
    so = await pesanan_bs_api(klien, h, db, KANDA, siap["cus"], krg)
    await ambil_kirim(klien, h, db, so["id"], krg[:1])               # SJ-1 → 4-1100 (bawaan)
    await glm.set_mapping(KUNCI_BS, KANDA, "4-1150", "uji BSK7 U3 — akun Penjualan BS khusus PT", AKTOR)
    try:
        await ambil_kirim(klien, h, db, so["id"], krg[1:])           # SJ-2 penutup → 4-1150 (pemetaan PT)
    finally:
        await glm.reset_mapping(KUNCI_BS, KANDA, "uji BSK7 U3 dipulihkan", AKTOR)
    jes = await _jurnal(db, "shipment_revenue", **{"ref.order_id": so["id"]})
    assert [_baris(je) for je in jes] == [[(PIUTANG, 102_000.0, 0.0), (PDPT_BS, 0.0, 102_000.0)],
                                          [(PIUTANG, 120_000.0, 0.0), ("4-1150", 0.0, 120_000.0)]]
    assert next(ln for ln in jes[1]["lines"] if ln["credit"])["mapping_key"] == KUNCI_BS
    assert _kredit(jes, {PDPT_BS, "4-1150"}) == 222_000.0
    assert (await gl.order_revenue_recognized(so["id"]))["revenue"] == 222_000.0   # tanpa dokumen pesanan: dibaca


# ═══ U4 — pesanan reguler tidak berubah ══════════════════════════════════════════════════════════════════════════════
async def test_BSK7_U4_reguler_tetap(db, siap):
    from services import bs_penjualan
    from services import gl_service as gl
    pid = await produk(db, f"Kain Reguler BSK7 {uid('x')[-4:]}")
    bs = await roll(db, KANDA, "BS", 40.0, product_id=pid, status="committed")    # pesanan lama memegang roll BS
    so = await _sisip_pesanan(db, KANDA, siap["cus"], pid, 40.0, 30_000.0, unit="yard", status="partially_shipped",
                              tanggal="2026-10-01T03:00:00+00:00")
    sj1 = await _sisip_sj(db, so, 15.0, [(bs, 15.0, 20_000.0)], "2026-10-05T03:00:00+00:00")
    await gl.post_order_revenue_and_cogs(so["id"])
    sj2 = await _sisip_sj(db, so, 25.0, [(bs, 25.0, 20_000.0)], "2026-10-06T03:00:00+00:00")
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"status": "shipped"}})
    await gl.post_order_revenue_and_cogs(so["id"])
    jes = await _jurnal(db, "shipment_revenue", **{"ref.order_id": so["id"]})
    assert len(jes) == 2
    for je, sj, nilai in ((jes[0], sj1, 450_000.0), (jes[1], sj2, 750_000.0)):
        num, no = so["number"], sj["shipment_no"]
        assert [(ln["account_code"], ln["debit"], ln["credit"], ln["description"]) for ln in je["lines"]
                if ln["debit"]] == [(PIUTANG, nilai, 0.0, f"Piutang {num} · {no}")]
        # baris pendapatan = baris lama `ACC_PENDAPATAN` persis (tanpa `mapping_key`, nama akun lama)
        assert [ln for ln in je["lines"] if ln["credit"]] == [
            {"account_code": PDPT, "account_name": "Pendapatan Penjualan", "debit": 0.0, "credit": nilai,
             "description": f"Penjualan {num} · {no}"}]
    assert _kredit(jes, {PDPT_BS}) == 0.0
    assert (await gl.order_revenue_recognized(so["id"]))["revenue"] == 1_200_000.0
    # pintu baris & kode akun untuk pesanan reguler = perilaku lama
    assert await bs_penjualan.baris_pendapatan({"id": so["id"]}, 450_000.0, "Penjualan X") == {
        "account_code": PDPT, "debit": 0.0, "credit": 450_000.0, "description": "Penjualan X"}
    assert await bs_penjualan.kode_pendapatan_pesanan({"id": so["id"], "entity_id": KANDA}) == [PDPT]


# ═══ U5 — jalur per pesanan (tunai tanpa surat jalan) ════════════════════════════════════════════════════════════════
async def test_BSK7_U5_tunai_per_pesanan(db, siap):
    from services import gl_service as gl
    so = await _sisip_pesanan(db, KANDA, siap["cus"], siap["campur"], 55.5, 4_000.0, unit="kg", status="done",
                              bs=True, tanggal="2026-10-20T03:00:00+00:00", payment_term_code="tunai")
    await gl.post_order_revenue_and_cogs(so["id"])
    (je,) = await _jurnal(db, "sales_order", source_id=so["id"])
    assert _baris(je) == [(KAS, 222_000.0, 0.0), (PDPT_BS, 0.0, 222_000.0)]
    assert next(ln for ln in je["lines"] if ln["account_code"] == PDPT_BS)["mapping_key"] == KUNCI_BS
    assert (await gl.order_revenue_recognized(so["id"]))["revenue"] == 222_000.0


# ═══ U6–U7 — pembaca pendapatan penjualan membaca kedua akun ═════════════════════════════════════════════════════════
@pytest.fixture(scope="module")
async def november(db, siap):
    """November `ent_kanda`: Pesanan BS 222.000 (karung bernilai 0) + pesanan reguler 300.000 (roll Rp 20.000/yd)."""
    from services import gl_service as gl
    krg = await karung(db, KANDA)
    so_bs = await _sisip_pesanan(db, KANDA, siap["cus"], siap["campur"], 55.5, 4_000.0, unit="kg", status="shipped",
                                 bs=True, tanggal="2026-11-05T03:00:00+00:00")
    await _sisip_sj(db, so_bs, 55.5, [(k, k["length_remaining"], 0.0) for k in krg], "2026-11-10T03:00:00+00:00")
    pid = await produk(db, f"Kain Reguler BSK7 {uid('x')[-4:]}")
    r = await roll(db, KANDA, "A", 10.0, product_id=pid, status="committed")
    so_reg = await _sisip_pesanan(db, KANDA, siap["cus"], pid, 10.0, 30_000.0, unit="yard", status="shipped",
                                  tanggal="2026-11-05T03:00:00+00:00")
    await _sisip_sj(db, so_reg, 10.0, [(r, 10.0, 20_000.0)], "2026-11-10T03:00:00+00:00")
    for so in (so_bs, so_reg):
        await gl.post_order_revenue_and_cogs(so["id"])
    return {"bs": so_bs, "reg": so_reg}


async def test_BSK7_U6_inv_km1(db, november):
    from services import incentive_facts
    await incentive_facts.rebuild()
    res = await incentive_facts.reconcile_revenue(KANDA, "2026-11")
    assert (res["ok"], res["selisih"], res["fakta"], res["buku"]) == (True, 0.0, 522_000.0, 522_000.0), res


async def test_BSK7_U7_profitabilitas(klien, siap, november):
    r = await klien.get("/api/finance/profitability", headers=siap["h"],
                        params={"start": "2026-11-01", "end": "2026-11-30", "entity_id": KANDA})
    assert r.status_code == 200, r.text
    rec = {x["key"]: x["amount"] for x in r.json()["reconciliation"]}
    assert (rec["other_income"], rec["unexplained"]) == (0, 0), rec
    assert (rec["margin"], rec["gross_profit_pl"]) == (322_000, 322_000), rec


# ═══ U8 — faktur pajak per surat jalan memakai DPP dari baris Penjualan BS ═══════════════════════════════════════════
async def test_BSK7_U8_faktur_pajak(db, siap):
    from services import config_resolver as resolver
    from services import config_service
    from services import gl_service as gl
    from services.tax_invoice_service import KUNCI_PEMICU, draft_for_shipment
    cus = await pelanggan_bs(db, KSC, npwp="01.234.567.8-901.000")
    pid = await produk(db, f"Kain Reguler BSK7 Pajak {uid('x')[-4:]}", base_unit="kg")
    await resolver.set_value(KUNCI_PEMICU, "surat_jalan", scope_type="entity", scope_id=KSC, actor="uji",
                             reason="uji BSK7 U8")
    hasil: Dict[str, Any] = {}
    try:
        for jenis, prod in (("bs", siap["campur"]), ("reguler", pid)):
            pr = await config_service.compute_order_pricing(
                [{"product_id": prod, "product_name": "Barang Uji BSK7", "sku": f"SKU-{prod}", "quantity": 55.5,
                  "base_quantity": 55.5, "unit": "kg", "price": 4_000}], entity_id=KSC)
            so = {"id": uid("so"), "number": f"SO/BSK7/{next(_n):03d}", "entity_id": KSC, "customer_id": cus["id"],
                  "customer_name": cus["name"], "status": "shipped", "payment_term_code": "NET30",
                  "payment_method": "kredit", "payments": [], "paid_total": 0.0, "payment_status": "unpaid",
                  "created_at": "2026-11-11T03:00:00+00:00", **pr}
            if jenis == "bs":
                so["quality_class"] = "bs"
                so["items"] = [{**it, "quality_class": "bs"} for it in so["items"]]
            assert (so["ppn_amount"], so["grand_total"]) == (24_420.0, 246_420.0), so
            await db.sales_orders.insert_one(dict(so))
            barang = (await karung(db, KSC) if jenis == "bs"
                      else [await roll(db, KSC, "A", 55.5, unit="kg", product_id=pid)])
            sj = await _sisip_sj(db, so, 55.5, [(k, k["length_remaining"], 0.0) for k in barang],
                                 "2026-11-12T03:00:00+00:00")
            await gl.post_order_revenue_and_cogs(so["id"])
            (je,) = await _jurnal(db, "shipment_revenue", source_id=sj["id"])
            akun = PDPT_BS if jenis == "bs" else PDPT
            assert _baris(je) == [(PIUTANG, 246_420.0, 0.0), (akun, 0.0, 222_000.0), (PPN_OUT, 0.0, 24_420.0)]
            fkt = await draft_for_shipment(so["id"], sj["shipment_no"], actor="uji")
            assert fkt, jenis
            hasil[jenis] = (fkt["total_amount"], fkt["dpp"], fkt["ppn_amount"], fkt["grand_total"])
    finally:
        await resolver.set_value(KUNCI_PEMICU, "pesanan", scope_type="entity", scope_id=KSC, actor="uji",
                                 reason="uji BSK7 U8 dipulihkan")
    assert hasil == {"bs": (222_000.0, 203_500.0, 24_420.0, 246_420.0),
                     "reguler": (222_000.0, 203_500.0, 24_420.0, 246_420.0)}, hasil
