"""G5-C / S15 — satu isi rincian pelanggan untuk komputer dan HP: ringkasan belanja 12 bulan, terakhir beli, jatuh tempo,
barang yang sering dibeli, faktur, harga khusus, retur, kunjungan. Semua lewat pintu kartu `GET /customers/{id}/card/…`.

Hitungan tangan Toko Rincian (PT ent_ksc; nilai tanpa PPN):
  O1 bulan ini   1.110.000 termasuk PPN 110.000 → 1.000.000 · Merah 10 + Biru 5 · dikirim, belum lunas
  O2 bulan ini     500.000 → Merah 20 · lunas, dikirim
  O3 13 bulan lalu 400.000 → Merah 5  (masuk dua belas bulan sebelumnya, bukan tren)
  O4 batal 9.000.000, O5 draf 7.000.000, O6 sample 100.000 → tidak pernah dihitung
  O7 milik sales lain, bulan ini, 2.000.000 → hanya terlihat pemegang cakupan semua
  Sales pemilik: 12 bulan = 1.500.000 dari 2 pesanan, rata-rata 750.000. Admin: 3.500.000 dari 3 pesanan.
  Barang (sales): Merah 3 pesanan, 35 yard, harga terakhir 12.000 · Biru 1 pesanan, 5 yard, sudah tidak dijual.

    python -m pytest "backend/tests_mem/test_GB_G5-C_rincian_pelanggan.py" -n 0 -q
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from services.book_date import tanggal_buku

pytestmark = pytest.mark.anyio
KSC, KANDA = "ent_ksc", "ent_kanda"
TOKO, MERAH, BIRU = "cus_g5c_rinci", "prd_g5cr_merah", "prd_g5cr_biru"


def _lalu(hari: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=hari)).isoformat()


def _so(sid, sales, *, at, total, ppn=0.0, status="shipped", bayar="unpaid", items=(), jenis="regular", ent=KSC):
    return {"id": sid, "number": sid.upper(), "entity_id": ent, "customer_id": TOKO, "customer_name": "Toko Rincian",
            "status": status, "payment_status": bayar, "order_type": jenis, "sales_id": sales["id"], "created_by": sales["id"],
            "created_at": at, "grand_total": float(total), "total_amount": float(total), "ppn_amount": float(ppn),
            "payments": [], "items": list(items)}


def _item(pid, qty, harga):
    return {"product_id": pid, "product_name": pid, "sku": pid.upper(), "quantity": qty, "base_quantity": qty, "unit": "yard",
            "base_unit": "yard", "price": float(harga), "subtotal": float(qty * harga)}


@pytest.fixture(scope="module")
async def dunia(db, aplikasi, akun):
    ani, budi = await akun("sales"), await akun("sales")
    await db.products.insert_many([
        {"id": MERAH, "sku": "MRH", "name": "Kain Merah", "base_unit": "yard", "status": "active", "price": 12_000},
        {"id": BIRU, "sku": "BRU", "name": "Kain Biru", "base_unit": "yard", "status": "inactive", "price": 9_000}])
    await db.customers.insert_one({"id": TOKO, "name": "Toko Rincian", "code": "TRC", "entity_id": KSC, "status": "active",
                                   "assigned_sales_id": ani["id"], "payment_profile": {"term_days": 30}})
    await db.sales_orders.insert_many([
        _so("so_g5cr_1", ani, at=_lalu(0.02), total=1_110_000, ppn=110_000, items=[_item(MERAH, 10, 12_000), _item(BIRU, 5, 9_000)]),
        _so("so_g5cr_2", ani, at=_lalu(0.03), total=500_000, bayar="paid", items=[_item(MERAH, 20, 11_000)]),
        _so("so_g5cr_3", ani, at=_lalu(396), total=400_000, bayar="paid", status="done", items=[_item(MERAH, 5, 10_000)]),
        _so("so_g5cr_4", ani, at=_lalu(0.01), total=9_000_000, status="cancelled", items=[_item(BIRU, 90, 9_000)]),
        _so("so_g5cr_5", ani, at=_lalu(0.01), total=7_000_000, status="draft", items=[_item(BIRU, 70, 9_000)]),
        _so("so_g5cr_6", ani, at=_lalu(0.01), total=100_000, jenis="sample", bayar="paid", items=[_item(BIRU, 1, 9_000)]),
        _so("so_g5cr_7", budi, at=_lalu(0.04), total=2_000_000, status="confirmed", items=[_item(MERAH, 1, 13_000)])])
    await db.tax_invoices.insert_one({"id": "fp_g5cr", "number": "FP-G5C-1", "order_id": "so_g5cr_1", "customer_id": TOKO,
                                      "entity_id": KSC, "status": "terbit", "faktur_date": tanggal_buku(), "created_at": _lalu(0)})
    await db.price_approvals.insert_many([
        {"id": "pra_g5cr_1", "customer_id": TOKO, "product_id": MERAH, "product_name": "Kain Merah", "normal_price": 12_000,
         "requested_price": 10_500, "unit": "yard", "status": "approved", "entity_id": KSC, "requested_by_id": ani["id"],
         "created_at": _lalu(20)},
        {"id": "pra_g5cr_2", "customer_id": TOKO, "product_id": BIRU, "product_name": "Kain Biru", "normal_price": 9_000,
         "requested_price": 8_000, "unit": "yard", "status": "approved", "scope": "order", "so_id": "so_g5cr_1", "entity_id": KSC,
         "requested_by_id": ani["id"], "created_at": _lalu(1)}])
    await db.customer_prices.insert_one({"id": "cpr_g5cr", "customer_id": TOKO, "product_id": MERAH, "sku": "MRH",
                                         "product_name": "Kain Merah", "base_unit": "yard", "sell_price": 11_500.0,
                                         "entity_id": KSC, "status": "active", "valid_from": _lalu(30), "valid_until": "",
                                         "created_at": _lalu(30)})
    await db.sales_returns.insert_many([
        {"id": "rtj_g5cr_1", "number": "RTJ-G5C-1", "customer_id": TOKO, "order_id": "so_g5cr_1", "order_number": "SO_G5CR_1",
         "entity_id": KSC, "status": "submitted", "return_type": "damaged", "created_at": _lalu(0.01),
         "items": [{"product_id": MERAH, "product_name": "Kain Merah", "sku": "MRH", "quantity_returned": 2, "unit": "yard"}]},   # nama kolom di data nyata
        {"id": "rtj_g5cr_2", "number": "RTJ-G5C-2", "customer_id": TOKO, "order_id": "so_g5cr_7", "order_number": "SO_G5CR_7",
         "entity_id": KSC, "status": "submitted", "return_type": "damaged", "created_at": _lalu(0.02), "items": []}])
    await db.hr_visits.insert_many([
        {"id": "visit_g5cr_1", "customer_id": TOKO, "user_id": ani["id"], "employee_name": "Ani", "date": "2026-12-01",
         "status": "done", "outcome": "order", "entity_id": KSC, "created_at": _lalu(5), "photos": [{"id": "f", "path": "rahasia"}]},
        {"id": "visit_g5cr_2", "customer_id": TOKO, "user_id": budi["id"], "employee_name": "Budi", "date": "2026-12-02",
         "status": "done", "outcome": "none", "entity_id": KSC, "created_at": _lalu(4)}])
    return {"ani": ani, "budi": budi}


async def _baca(klien, h, daftar, **params):
    r = await klien.get(f"/api/customers/{TOKO}/card/{daftar}", headers=h, params=params)
    assert r.status_code == 200, r.text
    return r.json()


async def test_ringkasan_belanja(klien, sesi, kepala_admin, dunia):
    b = (await _baca(klien, await sesi(dunia["ani"]), "summary"))["belanja"]
    assert (b["nilai"], b["jumlah"], b["rata_rata"]) == (1_500_000, 2, 750_000), b
    assert b["nilai_sebelumnya"] == 400_000 and (b["jumlah_semua"], b["nilai_semua"]) == (3, 1_900_000)
    assert len(b["bulan"]) == 12 and b["bulan"][-1]["bulan"] == tanggal_buku()[:7]
    assert b["bulan"][-1]["nilai"] + b["bulan"][-2]["nilai"] == 1_500_000   # -2: uji berjalan tepat sesudah ganti bulan
    assert b["terakhir"]["id"] == "so_g5cr_1" and b["terakhir"]["hari"] in (0, 1)
    semua = (await _baca(klien, kepala_admin, "summary"))["belanja"]
    assert (semua["nilai"], semua["jumlah"]) == (3_500_000, 3)


async def test_barang_sering_dibeli(klien, sesi, dunia):
    h = await sesi(dunia["ani"])
    ring = await _baca(klien, h, "summary")
    d = await _baca(klien, h, "products")
    assert [x["product_id"] for x in d["items"]] == [MERAH, BIRU] == [x["product_id"] for x in ring["barang"]]
    m, b = d["items"]
    assert (m["kali"], m["jumlah"], m["harga_terakhir"], m["jumlah_terakhir"], m["satuan"]) == (3, 35, 12_000, 10, "yard"), m
    assert m["product_name"] == "Kain Merah" and m["bisa_dipesan"] is True
    assert (b["kali"], b["jumlah"], b["bisa_dipesan"]) == (1, 5, False), b
    assert (await _baca(klien, h, "products", q="biru"))["total"] == 1


async def test_jatuh_tempo_sama_dengan_jadwal(klien, sesi, dunia):
    h = await sesi(dunia["ani"])
    t = (await _baca(klien, h, "summary"))["tagihan"]
    r = await klien.get(f"/api/customers/{TOKO}/billing-schedule", headers=h)
    assert r.status_code == 200 and t["belum_lunas"] == r.json()["totals"]["outstanding"], (t, r.json())


async def test_faktur(klien, sesi, dunia):
    h = await sesi(dunia["ani"])
    d = await _baca(klien, h, "invoices")
    # Hanya pesanan yang barangnya sudah keluar; pesanan sales lain, batal, draf, dan sample tidak ada.
    assert [x["id"] for x in d["items"]] == ["so_g5cr_1", "so_g5cr_2", "so_g5cr_3"], d
    satu = d["items"][0]
    assert (satu["grand_total"], satu["paid"], satu["outstanding"]) == (1_110_000, 0, 1_110_000)
    assert [f["number"] for f in satu["faktur_pajak"]] == ["FP-G5C-1"]
    assert [x["id"] for x in (await _baca(klien, h, "invoices", state="open"))["items"]] == ["so_g5cr_1"]


async def test_harga_khusus(klien, sesi, dunia):
    d = await _baca(klien, await sesi(dunia["ani"]), "prices")
    per = {x["id"]: x for x in d["items"]}
    assert set(per) == {"cpr_g5cr", "pra_g5cr_1", "pra_g5cr_2"}
    assert (per["cpr_g5cr"]["jenis"], per["cpr_g5cr"]["price"], per["cpr_g5cr"]["berlaku"]) == ("Harga langganan", 11_500, True)
    assert (per["pra_g5cr_1"]["price"], per["pra_g5cr_1"]["sku"], per["pra_g5cr_1"]["berlaku"]) == (10_500, "MRH", True)
    # Harga yang disetujui untuk satu pesanan tidak boleh terbaca sebagai harga yang masih berlaku.
    assert per["pra_g5cr_2"]["berlaku"] is False and d["items"][-1]["id"] == "pra_g5cr_2"


async def test_retur_dan_kunjungan_ikut_cakupan(klien, sesi, kepala_admin, dunia):
    h = await sesi(dunia["ani"])
    retur = (await _baca(klien, h, "returns"))["items"]
    assert [x["id"] for x in retur] == ["rtj_g5cr_1"]
    assert (retur[0]["items"][0]["quantity"], retur[0]["items"][0]["unit"]) == (2, "yard")   # jumlahnya ikut, bukan 0
    assert (await _baca(klien, kepala_admin, "returns"))["total"] == 2
    k = await _baca(klien, h, "visits")
    assert [x["id"] for x in k["items"]] == ["visit_g5cr_1"] and "photos" not in k["items"][0]
    assert [x["id"] for x in (await _baca(klien, kepala_admin, "visits"))["items"]] == ["visit_g5cr_2", "visit_g5cr_1"]


async def test_izin(klien, sesi, akun, peran_tanpa_acuan, dunia):
    # Izin melihat pelanggan saja: kunjungan dan ringkasan terbuka, isi yang memuat uang tidak ada.
    h = await sesi(await akun(await peran_tanpa_acuan({"customer": ["view"]}, label="G5-C lihat pelanggan")))
    r = await _baca(klien, h, "summary")
    assert r["belanja"] is None and r["tagihan"] is None and r["barang"] == []
    for daftar in ("products", "invoices", "prices", "returns"):
        assert (await klien.get(f"/api/customers/{TOKO}/card/{daftar}", headers=h)).status_code == 403, daftar
    # Sales lain yang bukan pemegang toko tidak bisa membuka satu pun.
    lain = await sesi(await akun("sales"))
    for daftar in ("summary", "products", "invoices", "prices", "returns", "visits"):
        assert (await klien.get(f"/api/customers/{TOKO}/card/{daftar}", headers=lain)).status_code == 403, daftar


async def test_bagian_kartu(klien, sesi, dunia):
    r = await klien.get(f"/api/customers/{TOKO}/360", headers=await sesi(dunia["ani"]))
    assert {"pesanan_sj", "barang", "faktur", "harga", "retur"} <= set(r.json()["sections_allowed"]), r.text


async def test_harga_tersamar_ikut_kelompoknya(db, dunia):
    import nominal_registry as nr
    for daftar in ("summary", "products", "invoices", "prices", "returns"):
        jenis = [j for pola, j in nr.JALUR if __import__("re").search(pola, f"/api/customers/{TOKO}/card/{daftar}")]
        assert jenis[:1] == ["rincian_pelanggan"], (daftar, jenis)
