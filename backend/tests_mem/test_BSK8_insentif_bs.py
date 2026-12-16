"""BSK Task 8 (spec `docs/superpowers/specs/2026-12-16-bs-kiloan-design.md` §11; keputusan pemilik 2) — Pesanan BS tidak
menambah komisi, omzet, dan uang masuk sales (`insentif.hitung_penjualan_bs`, bawaan mati, per PT pesanan).

Fixture (`ent_kanda`, Oktober 2026, satu sales S1): pesanan reguler 20 m × Rp 50.000 = 1.000.000 dan Pesanan BS
karung 55,5 kg × Rp 4.000 = 222.000; keduanya terkirim 10 Okt (jurnal lewat `gl_service.post_order_revenue_and_cogs`)
dan lunas tunai 20 Okt (kwitansi `ar_receipt_service.create_receipt`). Tarif komisi dipotret di baris pesanan: Rp 3.500
per satuan, batas margin tidak ada, pengali harga & capaian ×1.

Hitung tangan:
  U1  komisi S1 Oktober: reguler 20 × 3.500 = 70.000. Pesanan BS (55,5 × 3.500 = 194.250) tidak ikut → total 70.000.
  U2  Capaian Oktober: omzet 1.000.000, uang masuk 1.000.000 (bukan 1.222.000); telusur omzet/uang masuk tidak memuat
      pesanan BS.
  U3  pengaturan hidup di PT `ent_kanda`: omzet 1.000.000 + 222.000 = 1.222.000; uang masuk 1.222.000; komisi
      70.000 + 194.250 = 264.250. Pengaturan hidup di PT LAIN (`ent_ksc`) tidak mengubah `ent_kanda`.
  U4  `incentive_facts.reconcile_revenue(KANDA, "2026-10")`: fakta 1.222.000 = buku (Cr 4-1000 1.000.000 + Cr 4-1100
      222.000) → selisih 0, dengan pengaturan mati maupun hidup (fakta tidak diubah).
  U5  lembar insentif disahkan saat pengaturan hidup (potret omzet 1.222.000, uang masuk 1.222.000); pengaturan lalu
      dimatikan → Capaian hidup 1.000.000 tetapi lembar tersahkan tetap 1.222.000, dokumennya tidak berubah.
  U6  `saring_pesanan_bs`: 2.502 id → tiga kueri (1.000 + 1.000 + 502) (≤ 1.000 id per kueri); hanya Pesanan BS yang kembali.

    python -m pytest backend/tests_mem/test_BSK8_insentif_bs.py -n 0 -q
"""
from __future__ import annotations

import pytest

from core_utils import now_iso
from pembantu import AKTOR_UJI
from pembantu_bsk import harga_pt, jenis_campur, karung, pelanggan_bs, produk, roll, uid

pytestmark = pytest.mark.anyio

KANDA, KSC = "ent_kanda", "ent_ksc"
REK = "rek_bsk8"
KUNCI = "insentif.hitung_penjualan_bs"
OKT = {"period_type": "month", "period": "2026-10"}
TARIF = 3_500.0
URL = "/api/incentive/sheets"
K: dict = {}


def _iso(tgl: str) -> str:
    return f"{tgl}T03:00:00+00:00"


async def _hidup(nilai: bool, ent: str = KANDA) -> None:
    from services import config_resolver as resolver
    if nilai:
        await resolver.set_value(KUNCI, True, scope_type="entity", scope_id=ent, actor="uji", reason="uji BSK-T8")
    else:
        await resolver.clear_layer(KUNCI, scope_type="entity", scope_id=ent, actor="uji", reason="uji BSK-T8 selesai")


async def _pesanan(db, ent, cus, sales, pid, qty, harga, unit, nomor, *, bs=False):
    from services.commission_rules import aturan_pt, potret
    pt = await aturan_pt(ent)
    tarif = {"id": "irate_bsk8", "asal_tingkat": "artikel", "asal_lingkup": "pt", "per_unit_amount": TARIF,
             "margin_cap_pct": 0.0}
    total = round(qty * harga, 2)
    item = {"product_id": pid, "sku": f"SKU-{pid}", "product_name": "Barang Uji BSK8", "quantity": qty,
            "base_quantity": qty, "unit": unit, "base_unit": unit, "price": harga, "subtotal": total,
            "line_total": total, "discount_percent": 0, "unit_cost": 0, "price_source": "entity",
            "commission_rule": potret(tarif, pt, artikel={"id": f"tpl_{pid}", "nama": "Uji BSK8", "kode": nomor},
                                      sumber="pesanan", waktu=now_iso()),
            **({"quality_class": "bs"} if bs else {})}
    so = {"id": uid("so"), "number": nomor, "entity_id": ent, "customer_id": cus["id"], "customer_name": cus["name"],
          "status": "shipped", "payment_term_code": "NET30", "items": [item], "subtotal": total, "total_amount": total,
          "net_subtotal": total, "grand_total": total, "ppn_amount": 0.0, "payments": [], "paid_total": 0.0,
          "payment_status": "unpaid", "sales_id": sales["id"], "sales_name": sales["name"],
          "sales_team": [{"sales_id": sales["id"], "role": "pic", "split_pct": 100.0}],
          "created_at": _iso("2026-10-05"), "updated_at": _iso("2026-10-05"),
          **({"quality_class": "bs"} if bs else {})}
    await db.sales_orders.insert_one(dict(so))
    return so


async def _kirim(db, so, rolls):
    it = so["items"][0]
    await db.shipments.insert_one({
        "id": uid("shp"), "shipment_no": f"SJ/{so['number']}", "entity_id": so["entity_id"], "order_id": so["id"],
        "order_number": so["number"], "product_id": it["product_id"], "product_name": it["product_name"],
        "sku": it["sku"], "qty": it["quantity"], "unit": it["unit"],
        "rolls": [{"roll_id": r["id"], "lot": r.get("lot", ""), "length": p, "unit": it["unit"], "unit_cost": uc,
                   "extended_cost": round(uc * p, 2)} for r, p, uc in rolls],
        "status": "dispatched", "created_at": _iso("2026-10-10"), "gl_status": "pending"})


@pytest.fixture(scope="module")
async def f8(db, akun, kepala_admin):
    from services import ar_receipt_service as ars
    from services import gl_service as gl
    from services import incentive_facts, incentive_targets as itg
    from services import config_resolver as resolver
    await resolver.set_value("payment.variance_tolerance_rupiah", 0, scope_type="entity", scope_id=KANDA, actor="uji",
                             reason="uji BSK-T8")
    await db.bank_accounts.insert_one({"id": REK, "name": "BCA Kanda BSK8", "entity_id": KANDA, "account_type": "bank",
                                       "cash_type": "kas_besar", "is_active": True, "opening_balance": 0})
    s1 = await akun("sales", entitas=(KANDA,))
    await db.users.update_one({"id": s1["id"]}, {"$set": {"name": "Sales BSK8"}})
    s1["name"] = "Sales BSK8"
    await harga_pt(db, KANDA, await jenis_campur(), 4_000.0)
    cus = await pelanggan_bs(db, KANDA, assigned_sales_id=s1["id"],
                             sales_team=[{"sales_id": s1["id"], "role": "pic", "split_pct": 100.0}])
    await db.customers.update_one({"id": cus["id"]}, {"$set": {
        "assigned_sales_id": s1["id"], "sales_team": [{"sales_id": s1["id"], "role": "pic", "split_pct": 100.0}]}})
    # pesanan reguler 20 m × 50.000 (roll Rp 20.000/m)
    pid = await produk(db, f"Kain Reguler BSK8 {uid('x')[-4:]}", "meter")
    r = await roll(db, KANDA, "A", 20.0, product_id=pid, status="committed", unit="meter")
    reg = await _pesanan(db, KANDA, cus, s1, pid, 20.0, 50_000.0, "meter", "SO/BSK8/REG")
    await _kirim(db, reg, [(r, 20.0, 20_000.0)])
    # Pesanan BS: karung 25,5 + 30 kg (nilai 0) × 4.000
    krg = await karung(db, KANDA)
    bs = await _pesanan(db, KANDA, cus, s1, krg[0]["product_id"], 55.5, 4_000.0, "kg", "SO/BSK8/BS", bs=True)
    await _kirim(db, bs, [(k, k["length_remaining"], 0.0) for k in krg])
    for so in (reg, bs):
        await gl.post_order_revenue_and_cogs(so["id"])
    for so in (reg, bs):
        await ars.create_receipt({"customer_id": cus["id"], "entity_id": KANDA, "amount": so["grand_total"],
                                  "method": "transfer", "account_id": REK, "receipt_date": "2026-10-20",
                                  "allocations": [{"order_id": so["id"], "amount": so["grand_total"]}]}, AKTOR_UJI)
    await itg.save_target(KANDA, {"sales_id": s1["id"], "period_type": "month", "period": "2026-10",
                                  "target_sales_amount": 1_000_000, "target_collection_amount": 1_000_000}, AKTOR_UJI)
    comp = await itg.create_component(KANDA, {"code": "BLN8", "name": "Insentif Bulanan BSK8",
                                              "basis_period_type": "month", "columns": ["omzet", "pencairan"]},
                                      AKTOR_UJI)
    await incentive_facts.rebuild()
    return {"s1": s1, "reg": reg, "bs": bs, "comp": comp, "h": {**kepala_admin, "X-Entity-Id": KANDA}}


async def _capaian(klien, f8):
    r = await klien.get("/api/incentive/achievement", headers=f8["h"], params=OKT)
    assert r.status_code == 200, r.text
    rows = [x for x in r.json()["rows"] if x.get("sales_id") == f8["s1"]["id"]]
    assert len(rows) == 1, r.json()["rows"]
    return rows[0]


async def _komisi(f8):
    from services import sales_force_service as sfs
    return await sfs.compute_commission(f8["s1"]["id"], "2026-10", KANDA)


async def test_BSK8_U0_fixture_terbayar(db, f8):
    for so in (f8["reg"], f8["bs"]):
        o = await db.sales_orders.find_one({"id": so["id"]}, {"_id": 0})
        assert round(o["paid_total"], 2) == so["grand_total"], o   # kwitansi masuk ke pembayaran pesanan


async def test_BSK8_U1_komisi_tanpa_pesanan_bs(f8):
    h = await _komisi(f8)
    assert h["total_incentive"] == 70_000, h   # 20 m × 3.500; Pesanan BS 55,5 × 3.500 = 194.250 tidak ikut
    assert all(r.get("order_id") != f8["bs"]["id"] and r["sku"] != f8["bs"]["items"][0]["sku"]
               for r in h["breakdown"]), h["breakdown"]
    assert [r["qty_base"] for r in h["breakdown"] if r["commission"]] == [20.0], h["breakdown"]


async def test_BSK8_U2_capaian_tanpa_pesanan_bs(klien, f8):
    a = await _capaian(klien, f8)
    assert (a["omzet"], a["uang_masuk"], a["jumlah_pesanan"]) == (1_000_000, 1_000_000, 1), a
    for metrik in ("omzet", "uang_masuk"):
        r = await klien.get("/api/incentive/achievement/sources", headers=f8["h"],
                            params={**OKT, "metric": metrik, "sales_id": f8["s1"]["id"]})
        assert r.status_code == 200, r.text
        assert (r.json()["sum"], {i["so_id"] for i in r.json()["items"]}) == (1_000_000, {f8["reg"]["id"]}), r.json()


async def test_BSK8_U3_pengaturan_aktif(klien, f8):
    await _hidup(True)
    try:
        a = await _capaian(klien, f8)
        assert (a["omzet"], a["uang_masuk"], a["jumlah_pesanan"]) == (1_222_000, 1_222_000, 2), a
        assert (await _komisi(f8))["total_incentive"] == 264_250   # 70.000 + 194.250
    finally:
        await _hidup(False)
    assert (await _capaian(klien, f8))["omzet"] == 1_000_000       # kembali mati


async def test_BSK8_U3_pengaturan_pt_lain_tidak_bocor(klien, f8):
    await _hidup(True, KSC)
    try:
        a = await _capaian(klien, f8)
        assert (a["omzet"], a["uang_masuk"]) == (1_000_000, 1_000_000), a
        assert (await _komisi(f8))["total_incentive"] == 70_000
    finally:
        await _hidup(False, KSC)


async def test_BSK8_U4_rekonsiliasi_tetap_ok(f8):
    from services import incentive_facts
    from services.bs_penjualan import hitung_penjualan_bs
    for nilai in (False, True):
        if nilai:
            await _hidup(True)
        try:
            assert await hitung_penjualan_bs(KANDA) is nilai
            res = await incentive_facts.reconcile_revenue(KANDA, "2026-10")
            assert (res["ok"], res["selisih"], res["fakta"], res["buku"]) == (True, 0.0, 1_222_000.0, 1_222_000.0), res
        finally:
            if nilai:
                await _hidup(False)


async def test_BSK8_U5_lembar_tersahkan_tidak_berubah(klien, db, f8):
    h = f8["h"]
    await _hidup(True)
    try:
        r = await klien.post(URL, headers=h, json={"pay_period": "2026-11", "lines": [{
            "sales_id": f8["s1"]["id"], "component_id": f8["comp"]["id"], "basis_period_type": "month",
            "basis_period": "2026-10"}]})
        assert r.status_code == 200, r.text
        s = r.json()
        ln = s["lines"][0]
        assert (ln["snapshot"]["omzet"], ln["snapshot"]["uang_masuk"]) == (1_222_000, 1_222_000), ln["snapshot"]
        r = await klien.patch(f"{URL}/{s['id']}/lines/{ln['id']}", headers=h, json={"amount": 500_000})
        assert r.status_code == 200, r.text
        assert (await klien.post(f"{URL}/{s['id']}/submit", headers=h)).status_code == 200
        r = await klien.post(f"{URL}/{s['id']}/approve", headers=h, json={})
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "approved"
    finally:
        await _hidup(False)
    before = await db.incentive_sheets.find_one({"id": s["id"]}, {"_id": 0})
    # pengaturan kini mati: Capaian hidup berubah, lembar tersahkan tidak
    assert (await _capaian(klien, f8))["omzet"] == 1_000_000
    r = await klien.get(f"{URL}/{s['id']}", headers=h)
    assert r.status_code == 200, r.text
    ln = r.json()["lines"][0]
    assert (ln["snapshot"]["omzet"], ln["snapshot"]["uang_masuk"], ln["amount"]) == (1_222_000, 1_222_000, 500_000), ln
    assert await db.incentive_sheets.find_one({"id": s["id"]}, {"_id": 0}) == before


async def test_BSK8_U6_saring_pesanan_bs_per_seribu(db, f8, monkeypatch):
    from services import bs_penjualan
    ids = [f"so_x_{i:04d}" for i in range(2_500)] + [f8["bs"]["id"], f8["reg"]["id"], ""]
    panggilan = []

    class _Koleksi:
        @staticmethod
        def find(saring, *a, **kw):
            panggilan.append(len(saring["id"]["$in"]))
            return db.sales_orders.find(saring, *a, **kw)

    class _Pencatat:
        sales_orders = _Koleksi()
    monkeypatch.setattr(bs_penjualan, "db", _Pencatat())
    assert await bs_penjualan.saring_pesanan_bs(ids) == {f8["bs"]["id"]}
    assert panggilan == [1000, 1000, 502], panggilan   # 2.502 id unik (yang kosong dibuang)
    assert await bs_penjualan.saring_pesanan_bs([]) == set()


# ═══ Perbaikan review 1 — piutang (sisa & lewat tempo) dan dua PT ═══════════════════════════════════════════════════
async def _pesanan_bs_tambahan(db, ent, cus, sales, nomor, *, bayar: bool, rek: str = REK):
    """Pesanan BS satu karung 25 kg × 4.000 = 100.000, terkirim 10 Okt (NET30 → jatuh tempo 9 Nov); lunas 20 Okt bila `bayar`."""
    from services import ar_receipt_service as ars
    from services import gl_service as gl
    krg = await karung(db, ent, berat=(25.0,))
    so = await _pesanan(db, ent, cus, sales, krg[0]["product_id"], 25.0, 4_000.0, "kg", nomor, bs=True)
    await _kirim(db, so, [(k, k["length_remaining"], 0.0) for k in krg])
    await gl.post_order_revenue_and_cogs(so["id"])
    if bayar:
        await ars.create_receipt({"customer_id": cus["id"], "entity_id": ent, "amount": so["grand_total"],
                                  "method": "transfer", "account_id": rek, "receipt_date": "2026-10-20",
                                  "allocations": [{"order_id": so["id"], "amount": so["grand_total"]}]}, AKTOR_UJI)
    return so


async def _sales_baru(db, akun, ent_list, nama):
    s = await akun("sales", entitas=tuple(ent_list))
    await db.users.update_one({"id": s["id"]}, {"$set": {"name": nama}})
    s["name"] = nama
    return s


async def _toko(db, ent, s):
    cus = await pelanggan_bs(db, ent)
    await db.customers.update_one({"id": cus["id"]}, {"$set": {
        "assigned_sales_id": s["id"], "sales_team": [{"sales_id": s["id"], "role": "pic", "split_pct": 100.0}]}})
    return cus


@pytest.fixture(scope="module")
async def g8(db, akun, f8):
    """S2 (hanya `ent_kanda`): satu Pesanan BS BELUM dibayar 100.000. S3 (dua PT): Pesanan BS lunas 100.000 di tiap PT."""
    from services import incentive_facts
    await db.bank_accounts.insert_one({"id": "rek_bsk8_ksc", "name": "BCA KSC BSK8", "entity_id": KSC,
                                       "account_type": "bank", "cash_type": "kas_besar", "is_active": True,
                                       "opening_balance": 0})
    s2 = await _sales_baru(db, akun, (KANDA,), "Sales Piutang BSK8")
    so2 = await _pesanan_bs_tambahan(db, KANDA, await _toko(db, KANDA, s2), s2, "SO/BSK8/PIU", bayar=False)
    s3 = await _sales_baru(db, akun, (KANDA, KSC), "Sales Dua PT BSK8")
    so3k = await _pesanan_bs_tambahan(db, KANDA, await _toko(db, KANDA, s3), s3, "SO/BSK8/DUA-K", bayar=True)
    so3s = await _pesanan_bs_tambahan(db, KSC, await _toko(db, KSC, s3), s3, "SO/BSK8/DUA-S", bayar=True,
                                      rek="rek_bsk8_ksc")
    await incentive_facts.rebuild()
    return {"s2": s2, "so2": so2, "s3": s3, "so3k": so3k, "so3s": so3s}


async def _baris_capaian(klien, f8, sales_id, ent=KANDA, **params):
    r = await klien.get("/api/incentive/achievement", headers={**f8["h"], "X-Entity-Id": ent},
                        params={**OKT, **params})
    assert r.status_code == 200, r.text
    rows = [x for x in r.json()["rows"] if x.get("sales_id") == sales_id]
    return rows[0] if rows else {}


async def test_BSK8_R1_piutang_pesanan_bs(klien, f8, g8, monkeypatch):
    from datetime import datetime, timezone
    from services import book_date
    # Jam dibekukan 1 Des 2026 (WIB 07.00): posisi piutang periode Desember = 1 Des (> jatuh tempo 9 Nov).
    monkeypatch.setattr(book_date, "_sekarang", lambda: datetime(2026, 12, 1, 0, 0, tzinfo=timezone.utc))
    # Desember: posisi piutang = hari ini (beku). BS belum dibayar 100.000 → sisa & lewat tempo 100.000
    # hanya bila pengaturan hidup; mati → baris S2 tidak punya angka piutang.
    des = {"period_type": "month", "period": "2026-12"}
    mati = await _baris_capaian(klien, f8, g8["s2"]["id"], **des)
    assert (mati.get("sisa_piutang", 0), mati.get("lewat_tempo", 0)) == (0, 0), mati
    await _hidup(True)
    try:
        hidup = await _baris_capaian(klien, f8, g8["s2"]["id"], **des)
        assert (hidup["sisa_piutang"], hidup["lewat_tempo"]) == (100_000, 100_000), hidup
    finally:
        await _hidup(False)
    assert (await _baris_capaian(klien, f8, g8["s2"]["id"], **des)).get("sisa_piutang", 0) == 0


async def test_BSK8_R1_dua_pt_pengaturan_satu_pt(klien, f8, g8):
    from services import sales_force_service as sfs
    s3 = g8["s3"]["id"]
    # Mati di keduanya: tidak ada angka dari Pesanan BS di PT mana pun.
    for ent in (KANDA, KSC):
        a = await _baris_capaian(klien, f8, s3, ent)
        assert (a.get("omzet", 0), a.get("uang_masuk", 0)) == (0, 0), (ent, a)
        assert (await sfs.compute_commission(s3, "2026-10", ent))["total_incentive"] == 0
    # Hidup hanya di ent_kanda: hanya Pesanan BS ent_kanda (100.000; komisi 25 × 3.500 = 87.500) yang dihitung.
    await _hidup(True)
    try:
        k = await _baris_capaian(klien, f8, s3, KANDA)
        s = await _baris_capaian(klien, f8, s3, KSC)
        assert (k["omzet"], k["uang_masuk"]) == (100_000, 100_000), k
        assert (s.get("omzet", 0), s.get("uang_masuk", 0)) == (0, 0), s
        assert (await sfs.compute_commission(s3, "2026-10", KANDA))["total_incentive"] == 87_500
        assert (await sfs.compute_commission(s3, "2026-10", KSC))["total_incentive"] == 0
    finally:
        await _hidup(False)
