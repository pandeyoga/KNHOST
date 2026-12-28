"""G5-A putaran 2 — Terkirim di dasbor = pendapatan penjualan di buku besar, juga sesudah koreksi naik (nota debit), nota
koreksi atas beberapa barang, dan koreksi atas pesanan yang baru terkirim sebagian. Angka insentif tidak ikut berubah.

Koreksi dibuat lewat `/api/amendments` lalu disetujui akun kedua; surat jalan dijurnal fungsi yang dipakai tombol kirim.
Pesanan contoh: A 100 m × 10.000 + B 50 m × 20.000 = 2.000.000 tanpa PPN, dibagi dua sales (sepertiga : dua pertiga).
"""
from __future__ import annotations

import itertools

import pytest

from core_utils import now_iso
from pembantu import koreksi_pesanan, AKTOR_UJI
from pembantu_plg import pelanggan

KSC = "ent_ksc"
PENDAPATAN = "4-1000"
SELALU = "periode=bebas&dari=2020-01-01&sampai=2029-12-01&banding=tidak"
pytestmark = pytest.mark.anyio
_n = itertools.count(1)


@pytest.fixture(scope="module")
async def dunia(db, akun, sesi):
    from services import amendment_service
    await amendment_service.ensure_reasons()
    for k in ("sales_orders", "shipments", "credit_notes", "sales_returns", "journal_entries"):
        await db[k].delete_many({})
    await db.products.insert_many([
        {"id": "nA", "sku": "NA", "name": "Kain A", "color": "Navy", "category": "Woven", "base_unit": "meter"},
        {"id": "nB", "sku": "NB", "name": "Kain B", "color": "Merah", "category": "Batik", "base_unit": "meter"}])
    s1, s2 = await akun("sales", entitas=(KSC,)), await akun("sales", entitas=(KSC,))
    toko = await pelanggan(db, nama="Toko Nota", sales_id=s1["id"], city="Bandung", segment="Distributor")
    return {"s1": s1, "s2": s2, "toko": toko, "h2": await sesi(await akun("admin"))}


@pytest.fixture
async def bersih(db):
    for k in ("sales_orders", "shipments", "credit_notes", "sales_returns", "journal_entries", "doc_amendments",
              "fact_shipment_sales", "fact_collections", "ai_fact_state"):
        await db[k].delete_many({})


async def _pesanan(db, dunia, created_at=""):
    from services import config_service
    i = next(_n)
    brs = [{"product_id": p, "product_name": f"Kain {p[1]}", "sku": p.upper(), "category": k, "quantity": q, "base_quantity": q,
            "unit": "meter", "base_unit": "meter", "price": h} for p, k, q, h in (("nA", "Woven", 100, 10_000),
                                                                                 ("nB", "Batik", 50, 20_000))]
    pr = await config_service.compute_order_pricing(brs, entity_id=KSC, tax_override="non_ppn")
    so = {"id": f"so_nota{i}", "number": f"SO/NOTA/{i:03d}", "entity_id": KSC, "customer_id": dunia["toko"]["id"],
          "customer_name": "Toko Nota", "status": "confirmed", "payment_term_code": "NET30", "payment_method": "kredit",
          "tax_override": "non_ppn", "allocations": [], "payments": [], "paid_total": 0.0, "payment_status": "unpaid",
          "sales_attribution": [{"sales_id": dunia["s1"]["id"], "split": 1 / 3}, {"sales_id": dunia["s2"]["id"], "split": 2 / 3}],
          "created_at": created_at or now_iso(), "updated_at": now_iso(),
          **{k: pr[k] for k in ("items", "total_amount", "net_subtotal", "dpp", "ppn_rate", "ppn_mode", "ppn_amount",
                                "grand_total", "order_discount_percent", "tax_snapshot")}}
    assert so["grand_total"] == 2_000_000
    await db.sales_orders.insert_one(dict(so))
    return so


async def _kirim(db, so, pid, qty, *, penutup, waktu=""):
    from services import gl_service
    i = next(_n)
    await db.shipments.insert_one({
        "id": f"shp_nota{i}", "shipment_no": f"SJ/NOTA/{i}", "entity_id": KSC, "order_id": so["id"], "product_id": pid,
        "qty": qty, "unit": "meter", "rolls": [], "status": "dispatched", "created_at": waktu or now_iso(),
        "updated_at": waktu or now_iso()})
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"status": "shipped" if penutup else "partially_shipped",
                                                                 "updated_at": now_iso()}})
    await gl_service.post_order_revenue_and_cogs(so["id"])


async def _kirim_semua(db, so):
    await _kirim(db, so, "nA", 100, penutup=False)
    await _kirim(db, so, "nB", 50, penutup=True)


async def _koreksi(klien, h1, h2, so, *ubah, **lain):
    r = await koreksi_pesanan(klien, headers=h1, json={
        "doc_type": "sales_order", "doc_id": so["id"], "reason_code": "price_correction", "note": "uji nota",
        "changes": [{"product_id": p, "field": f, "to": v} for p, f, v in ubah], **lain})
    assert r.status_code == 200, r.text
    amd = r.json()
    if amd["status"] == "pending_approval":
        d = await klien.post(f"/api/amendments/{amd['id']}/decision", headers=h2, json={"action": "approve", "note": "uji"})
        assert d.status_code == 200, d.text
    return amd["id"]


async def _buku(db, bulan=""):
    v = 0.0
    async for je in db.journal_entries.find({"entity_id": KSC, "status": {"$ne": "void"}}, {"_id": 0, "date": 1, "lines": 1}):
        if str(je["date"]).startswith(bulan):
            v += sum(float(x.get("credit") or 0) - float(x.get("debit") or 0) for x in je["lines"]
                     if x["account_code"] == PENDAPATAN)
    return round(v, 2)


async def _segar():
    from services import analytics_facts, incentive_facts
    await analytics_facts.rebuild_facts()
    await incentive_facts.sync()


async def _dasbor(klien, h, tambah=""):
    r = await klien.get(f"/api/penjualan/ringkasan?{SELALU}{tambah}", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


async def _rinci(klien, h, belah):
    r = await klien.get(f"/api/penjualan/rincian?{SELALU}&belah={belah}", headers=h)
    assert r.status_code == 200, r.text
    d = r.json()
    return {x["nama"]: x["terkirim"] for x in d["items"]}, d["jumlah"]["terkirim"]


async def _insentif(klien, h):
    """Capaian insentif bulan ini tanpa jam & pencocokan (yang memang berubah)."""
    from services.analytics_time import now_wib
    r = await klien.get("/api/incentive/achievement", headers={**h, "X-Entity-Id": KSC},
                        params={"period_type": "month", "period": now_wib().strftime("%Y-%m")})
    assert r.status_code == 200, r.text
    d = r.json()
    kunci = ("sales_id", "omzet", "retur", "omzet_bersih", "jumlah_pesanan", "margin_pct", "realisasi_harga_pct")
    return sorted([tuple(x.get(k) for k in kunci) for x in d["rows"]]), d["reconciliation"]


# ── Koreksi naik ─────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_G5A_N1_koreksi_naik_masuk_terkirim_insentif_tetap(klien, kepala_admin, db, dunia, bersih):
    from services import incentive_facts
    so = await _pesanan(db, dunia)
    await _kirim_semua(db, so)
    await _segar()
    assert (await _dasbor(klien, kepala_admin))["kartu"]["terkirim"]["nilai"] == 2_000_000 == await _buku(db)
    sebelum, cocok = await _insentif(klien, kepala_admin)
    assert cocok["omzet_ok"] is True and sum(x[1] for x in sebelum) == 2_000_000

    await _koreksi(klien, kepala_admin, dunia["h2"], so, ("nA", "price", 11_000), ("nB", "price", 21_001))
    nota = await db.credit_notes.find_one({"order_id": so["id"]}, {"_id": 0})
    assert (nota["kind"], nota["status"], nota["net_amount"]) == ("debit_note", "posted", 150_050), nota
    assert await _buku(db) == 2_150_050
    await _segar()                                                   # penyusul biasa, bukan bangun ulang
    d = await _dasbor(klien, kepala_admin)
    assert d["kartu"]["terkirim"]["nilai"] == 2_150_050
    assert {x["kunci"]: x["nilai"] for x in d["isi_terkirim"]} == {"kirim": 2_000_000, "koreksi_naik": 150_050}
    assert d["kartu"]["pesanan"]["nilai"] == 2_000_000               # dokumen pesanan tidak diubah

    per, jumlah = await _rinci(klien, kepala_admin, "barang")
    assert per == {"Kain A": 1_100_000, "Kain B": 1_050_050} and jumlah == 2_150_050
    r = await klien.get(f"/api/penjualan/dokumen?{SELALU}&ukuran=terkirim", headers=kepala_admin)
    naik = [x for x in r.json()["items"] if x["jenis"] == "koreksi_naik"]
    assert [(x["nomor"], x["nilai"], bool(x["jenis_label"])) for x in naik] == [(nota["number"], 150_050, True)]

    sesudah, cocok = await _insentif(klien, kepala_admin)            # arti insentif tidak berubah
    assert sesudah == sebelum
    assert cocok["omzet_ok"] is True and cocok["omzet_diff"] == 0    # pencocokan mengenal jenis baru
    # bangun ulang penuh = isi yang disusulkan
    assert await incentive_facts.rebuild_diff() == []
    await incentive_facts.rebuild()
    assert (await _dasbor(klien, kepala_admin))["kartu"]["terkirim"]["nilai"] == 2_150_050
    assert (await _insentif(klien, kepala_admin))[0] == sebelum


@pytest.mark.parametrize("harga,akhir", [(12_000, 2_200_000), (8_000, 1_800_000)])
async def test_G5A_N2_koreksi_saat_baru_terkirim_sebagian(klien, kepala_admin, db, dunia, bersih, monkeypatch, harga, akhir):
    """Buku besar mengakui bagian yang sudah terkirim saat nota terbit, sisanya bersama kiriman berikutnya. Terkirim
    mengikuti per bulan, bukan hanya jumlah akhirnya."""
    from services import credit_note_service as cns
    from services import incentive_facts
    so = await _pesanan(db, dunia, "2026-10-01T03:00:00+00:00")
    await _kirim(db, so, "nA", 40, penutup=False, waktu="2026-10-05T03:00:00+00:00")
    monkeypatch.setattr(cns, "now_iso", lambda: "2026-10-20T03:00:00+00:00")
    naik = harga > 10_000
    n = await cns.issue(kind="debit_note" if naik else "credit_note", source="amendment", order=so, number=f"N-{next(_n)}",
                        net=abs(harga - 10_000) * 100, ppn=0, actor=AKTOR_UJI, refs={"reason_label": "Koreksi harga"},
                        lines=[{"product_id": "nA", "field": "price", "from": 10_000, "to": harga}])
    n = await cns.settle(n["id"], AKTOR_UJI)
    monkeypatch.undo()
    assert n["status"] == "posted" and n["deferred_net"] > 0, n
    await _kirim(db, so, "nA", 60, penutup=False, waktu="2026-11-05T03:00:00+00:00")
    await _kirim(db, so, "nB", 50, penutup=True, waktu="2026-12-05T03:00:00+00:00")
    assert await _buku(db) == akhir
    await _segar()
    for bulan in ("2026-10", "2026-11", "2026-12"):
        r = await klien.get(f"/api/penjualan/ringkasan?periode=bebas&dari={bulan}-01&sampai={bulan}-28&banding=tidak",
                            headers=kepala_admin)
        assert r.json()["kartu"]["terkirim"]["nilai"] == await _buku(db, bulan), bulan
        assert (await incentive_facts.reconcile_revenue(KSC, bulan))["selisih"] == 0, bulan
    assert (await _rinci(klien, kepala_admin, "barang"))[0] == {"Kain A": 100 * harga, "Kain B": 1_000_000}
    assert await incentive_facts.rebuild_diff() == []
    # dasar insentif: nota kredit utuh pada tanggal nota seperti sebelumnya; nota debit tidak ikut
    r = await db.fact_shipment_sales.find({"untuk": {"$ne": "dasbor"}, "source_id": n["id"]}, {"_id": 0}).to_list(None)
    assert (round(sum(x["net"] for x in r), 2), {x["period"] for x in r}) == ((0, set()) if naik else (-200_000, {"2026-10"}))


# ── Nota atas beberapa barang ────────────────────────────────────────────────────────────────────────────────────────
async def test_G5A_N3_nota_beberapa_barang_dibagi_menurut_barisnya(klien, kepala_admin, db, dunia, bersih):
    from services import incentive_facts
    so = await _pesanan(db, dunia)
    await _kirim_semua(db, so)
    await _koreksi(klien, kepala_admin, dunia["h2"], so, ("nA", "price", 9_000), ("nB", "price", 19_000))   # 100.000 + 50.000
    # retur dua barang, bagi rata tidak habis: 100.000,01 atas nilai baris 1 : 2
    await db.sales_returns.insert_one({"id": "ret_n3", "number": "RJ-N3", "order_id": so["id"], "entity_id": KSC,
                                       "status": "approved", "approved_at": now_iso(), "created_at": now_iso()})
    await db.credit_notes.insert_one({
        "id": "cn_n3", "number": "NK-N3", "order_id": so["id"], "entity_id": KSC, "status": "posted", "return_id": "ret_n3",
        "net_amount": 100_000.01, "ppn_amount": 0, "created_at": now_iso(), "updated_at": now_iso(),
        "lines": [{"product_id": "nA", "quantity": 4, "line_total": 40_000}, {"product_id": "nB", "quantity": 4, "line_total": 80_000}]})
    await _segar()
    d = await _dasbor(klien, kepala_admin)
    total = d["kartu"]["terkirim"]["nilai"]
    assert total == round(2_000_000 - 150_000 - 100_000.01, 2)
    per, jumlah = await _rinci(klien, kepala_admin, "barang")
    assert set(per) == {"Kain A", "Kain B"}, per                      # tidak ada lagi "Tanpa rincian barang"
    assert jumlah == total == round(sum(per.values()), 2)
    assert abs(per["Kain A"] - (900_000 - 33_333.34)) < 0.02 and abs(per["Kain B"] - (950_000 - 66_666.67)) < 0.02
    for belah, harap in (("kategori", {"Woven", "Batik"}), ("warna", {"Navy", "Merah"})):
        p, j = await _rinci(klien, kepala_admin, belah)
        assert set(p) == harap and j == total == round(sum(p.values()), 2)
    for pid, nama in (("nA", "Kain A"), ("nB", "Kain B")):           # saringan = barisnya
        assert (await _dasbor(klien, kepala_admin, f"&barang={pid}"))["kartu"]["terkirim"]["nilai"] == per[nama]
    # insentif membaca nota apa adanya: satu baris per sales tanpa barang, nilai utuh
    for nid, nilai in (("cn_n3", -100_000.01), ((await db.credit_notes.find_one({"source": "amendment"}))["id"], -150_000)):
        r = await db.fact_shipment_sales.find({"source_id": nid, "untuk": {"$ne": "dasbor"}}, {"_id": 0}).to_list(None)
        assert len(r) == 2 and {x["product_id"] for x in r} == {""} and round(sum(x["net"] for x in r), 2) == nilai
        for sid in (dunia["s1"]["id"], dunia["s2"]["id"]):           # bagian tiap sales sama di kedua pembacaan
            b = await db.fact_shipment_sales.find({"source_id": nid, "sales_id": sid, "untuk": "dasbor"}).to_list(None)
            assert round(sum(x["net"] for x in b), 2) == next(x["net"] for x in r if x["sales_id"] == sid)
    assert await incentive_facts.rebuild_diff() == []


async def test_G5A_N4_diskon_pesanan_dan_koreksi_berlawanan_arah(klien, kepala_admin, db, dunia, bersih):
    await db.system_settings.update_one({"scope": KSC}, {"$set": {"sales.allow_order_discount": True}}, upsert=True)
    so = await _pesanan(db, dunia)
    await _kirim_semua(db, so)
    await _koreksi(klien, kepala_admin, dunia["h2"], so, order_discount_percent=10)      # semua barang turun 10%
    await _segar()
    assert (await _rinci(klien, kepala_admin, "barang"))[0] == {"Kain A": 900_000, "Kain B": 900_000}
    # A naik 90.000 (sesudah diskon), B turun 180.000 → satu nota kredit 90.000
    await _koreksi(klien, kepala_admin, dunia["h2"], so, ("nA", "price", 11_000), ("nB", "price", 16_000))
    await _segar()
    per, jumlah = await _rinci(klien, kepala_admin, "barang")
    assert per == {"Kain A": 990_000, "Kain B": 720_000} and jumlah == 1_710_000 == await _buku(db)


def test_G5A_N5_bagi_sisa_ke_baris_terbesar():
    from services.incentive_facts import bagi_bobot
    assert bagi_bobot(100.0, [1, 1, 1.5]) == [28.57, 28.57, 42.86]
    assert bagi_bobot(-0.05, [1, 3]) == [-0.01, -0.04]
    assert bagi_bobot(70.0, [100, -30]) == [100.0, -30.0]            # arah berlawanan dalam satu nota
    assert bagi_bobot(10.0, [5, -5]) == [5.0, 5.0]                   # tidak bisa disebanding → menurut besarnya
    assert bagi_bobot(10.0, []) == []
