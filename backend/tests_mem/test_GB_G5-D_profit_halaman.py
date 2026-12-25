"""G5-D — Profitabilitas pada data besar: layar meminta satu rincian per blok lalu pelengkapnya; angkanya sama dengan laporan lengkap."""
import pytest

from tests_mem.g5d_catat import catat

PT, PT2 = "ent_g5dp_a", "ent_g5dp_b"
DIMS = ("by_product", "by_category", "by_customer", "by_sales", "by_entity")
URL = "/api/finance/profitability"
P = {"start": "2026-03-01", "end": "2026-04-30"}


@pytest.fixture(scope="module")
async def isi(aplikasi, db):
    so, sj = [], []
    for i in range(90):
        pt, tgl = (PT if i % 3 else PT2), f"2026-{3 + i % 3:02d}-10T03:00:00+00:00"   # sepertiga di luar periode
        ada = i % 8 != 0                                                             # tiap kedelapan (kedua PT): pesanan lama tanpa surat jalan
        so.append({"id": f"so_g5dp_{i}", "number": f"SO-P{i}", "entity_id": pt, "status": "shipped" if i % 2 else "done", "order_type": "regular",
                   "customer_id": f"cus_g5dp_{i % 7}" if i % 5 else "", "customer_name": f"Toko {i % 7}", "sales_id": f"u_g5dp_{i % 4}", "created_at": tgl,
                   "grand_total": 1110 + 111 * i, "ppn_amount": 110 + 11 * i, "catatan_panjang": "x" * 500, "history": [{"a": "y" * 300}],
                   "items": [{"product_id": f"prd_g5dp_{(i + n) % 40}", "product_name": f"Kain {(i + n) % 40}", "category": "Rajut" if n else "Tenun", "sku": "S",
                              "quantity": 3 + n, "base_quantity": 3 + n, "unit": "kg" if n else "yard", "base_unit": "kg" if n else "yard",
                              "line_total": 300 + 7 * i + n, "unit_cost": 40 + n} for n in range(2)]})
        if ada:
            sj += [{"id": f"sj_g5dp_{i}_{n}", "order_id": f"so_g5dp_{i}", "status": "delivered", "product_id": f"prd_g5dp_{(i + n) % 40}", "qty": 2, "created_at": tgl,
                    "rolls": [{"id": f"r{i}{n}", "length": 2, "unit_cost": 0 if i % 4 == 0 else 45.5, **({"extended_cost": 91.13} if i % 7 == 0 else {})}]} for n in range(2)]
    await db.products.insert_many([{"id": f"prd_g5dp_{n}", "sku": f"G5DP-{n}", "name": f"Kain {n}", "base_unit": "yard", "harga_pokok": 30 + n if n % 3 else 0} for n in range(40)])
    await db.customers.insert_many([{"id": f"cus_g5dp_{n}", "name": f"Toko {n}", "entity_id": PT, "assigned_sales_id": "u_g5dp_1"} for n in range(7)])
    await db.business_entities.insert_many([{"id": PT, "short_name": "PT A", "legal_name": "PT A", "code": "PTA", "status": "active"}, {"id": PT2, "short_name": "PT B", "legal_name": "PT B", "code": "PTB", "status": "active"}])
    await db.sales_orders.insert_many(so)
    await db.shipments.insert_many(sj)
    await db.credit_notes.insert_one({"id": "cn_g5dp", "number": "CN-P", "entity_id": PT, "order_id": "so_g5dp_1", "customer_id": "cus_g5dp_1", "status": "issued", "kind": "return",
                                      "created_at": "2026-04-02T03:00:00+00:00", "net_amount": 250, "cogs_amount": 90,
                                      "lines": [{"product_id": "prd_g5dp_1", "product_name": "Kain 1", "quantity": 1, "line_total": 250, "unit": "yard"}]})
    # jurnal: penjualan biasa (tidak menyumbang "pendapatan lain") dan denda (menyumbang)
    await db.journal_entries.insert_many([
        {"id": f"je_g5dp_{i}", "number": f"JE-P{i}", "entity_id": PT, "status": "posted", "date": "2026-03-15", "source_type": "penalty" if i == 0 else "shipment_revenue", "source_id": f"x{i}",
         "lines": [{"account_code": "1-1200", "debit": 1000, "credit": 0}, {"account_code": "4-9300" if i == 0 else "4-1000", "debit": 0, "credit": 1000}], "total_debit": 1000, "total_credit": 1000}
        for i in range(30)])
    yield
    for k, awal in (("products", "prd_"), ("customers", "cus_"), ("sales_orders", "so_"), ("shipments", "sj_"), ("credit_notes", "cn_"), ("journal_entries", "je_"), ("business_entities", "ent_")):
        await db[k].delete_many({"id": {"$regex": f"^{awal}g5dp"}})


async def test_potongan_layar_sama_dengan_laporan_lengkap(isi):
    from services import profitability_service as ps
    for ent, saring in ((PT, {"entity_id": PT}), (None, {"entity_id": {"$in": [PT, PT2]}})):
        for awal, akhir in (("2026-03-01", "2026-04-30"), (None, None), ("2026-04-01", None)):
            penuh = await ps.profitability(awal, akhir, saring, ent)
            assert penuh["totals"]["revenue"] and penuh["legacy_orders"]
            for d in DIMS:
                baris, mulai = [], 0
                while True:
                    s = await ps.realisasi_layar(awal, akhir, saring, ent, d, mulai, 11)
                    assert {k: s[k] for k in ("totals", "monthly", "legacy_orders", "period")} == {k: penuh[k] for k in ("totals", "monthly", "legacy_orders", "period")}
                    assert (s["jumlah"], s["teratas"]) == (len(penuh[d]), penuh[d][:8]) and len(s["rows"]) <= 11
                    baris += s["rows"]
                    mulai += 11
                    if mulai >= s["jumlah"]:
                        break
                assert baris == penuh[d], (ent, awal, d)
            lain = await ps.pelengkap_layar(awal, akhir, saring, ent)
            assert lain["estimate"]["totals"] == penuh["estimate"]["totals"] and lain["reconciliation"] == penuh["reconciliation"]
    assert {r["key"]: r["amount"] for r in lain["reconciliation"]}["other_income"] == 0   # denda Maret di luar rentang April


async def test_pesanan_dibaca_kolom_yang_dipakai_saja(isi, db, monkeypatch):
    from services import profitability_service as ps
    with catat(monkeypatch, db) as c:
        r = await ps.profitability("2026-03-01", "2026-04-30", {"entity_id": PT}, PT)
    assert {x["key"]: x["amount"] for x in r["reconciliation"]}["other_income"] == 1000
    for b in c.baca("sales_orders") + c.baca("shipments"):
        assert b.kolom and "items" not in b.kolom and "history" not in b.kolom and any(v == 1 for v in b.kolom.values()), b.kolom
    jurnal = [b for b in c.baca("journal_entries") if b.cara == "find" and "lines" in str(b.saring)]
    assert jurnal and sum(b.dokumen for b in jurnal) <= 1, "jurnal penjualan biasa ikut dibaca untuk mencari pendapatan lain"


async def test_jawaban_layar(isi, klien, kepala_admin, akun, sesi, peran_tanpa_acuan):
    async def ambil(kepala=kepala_admin, **k):
        return await klien.get(URL, headers=kepala, params={**P, "entity_id": PT, **k})
    r = (await ambil(bagian="realisasi", dimensi="by_customer", baris=3)).json()
    assert len(r["rows"]) == 3 and r["jumlah"] > 3 and "estimate" not in r and "reconciliation" not in r and "by_product" not in r and "scope_meta" in r
    assert set((await ambil(bagian="pelengkap")).json()) == {"period", "estimate", "reconciliation", "scope_meta"}
    assert set(DIMS) <= set((await ambil()).json()), "bentuk lama tetap"
    salah = await ambil(bagian="realisasi", dimensi="by_salah")
    assert salah.status_code == 400 and "Pilihan rincian" in salah.json()["detail"]
    # tanpa izin HPP & Margin: nilai biaya dan pencocokan tidak ikut di kedua bagian
    kepala = await sesi(await akun(await peran_tanpa_acuan({"accounting": ["view"]})))
    tanpa = await ambil(kepala, bagian="realisasi")
    if tanpa.status_code == 200:
        assert all("margin" not in x and "cogs" not in x for x in [*tanpa.json()["rows"], *tanpa.json()["teratas"], tanpa.json()["totals"]])
        lain = (await ambil(kepala, bagian="pelengkap")).json()
        assert "reconciliation" not in lain and "margin" not in lain["estimate"]["totals"]
