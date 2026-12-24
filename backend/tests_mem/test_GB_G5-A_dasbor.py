"""G5-A — Dasbor Penjualan (`/api/penjualan/*`): angka dihitung tangan, cakupan data peran, izin, nominal, dan unduhan.

Pesanan (semua tanpa PPN kecuali disebut; `p1` Kain Satu/Woven/Navy, `p2` Kain Dua/Batik/Merah):
  2026-11-03 Toko A  p1 600.000 + p2 400.000 (+PPN 110.000)  sales 1            → 1.000.000
  2026-11-04 Toko B  p1 500.000                              sales 1 & 2 (50:50) →   500.000
  2026-11-10 Toko A  p2 300.000  BATAL                                           → tidak dihitung
  2026-11-06 Toko A  p1  50.000  SAMPLE                                          → tidak dihitung
  2026-10-05 Toko A  p1 800.000                              sales 1
  2026-10-31 Toko B  p2 250.000                              sales 2
  2025-11-02 Toko A  p1 200.000                              sales 1
  2026-11-05 Toko K  p1 900.000  PT Kanda                    sales 3
Toko A = Bandung/Distributor, Toko B = tanpa kota/Wholesale. Terkirim: pesanan 3 Nov dikirim 12 Nov (p1 600.000,
p2 400.000), retur p1 18 Nov (−400.000).
November: Pesanan 1.500.000, 2 pesanan, rata-rata 750.000, 2 pelanggan, Terkirim 600.000.
"""
from __future__ import annotations

import io

import pytest

from pembantu_plg import pelanggan, pesanan

KSC, KANDA = "ent_ksc", "ent_kanda"
NOV = "periode=bebas&dari=2026-11-01&sampai=2026-11-30"
pytestmark = pytest.mark.anyio


def _item(pid, total, qty=10):
    return {"product_id": pid, "sku": pid.upper(), "product_name": "", "line_code": "woven", "quantity": qty,
            "base_quantity": qty, "unit": "yard", "base_unit": "yard", "price": total / qty, "line_total": total,
            "unit_cost": 0}


@pytest.fixture(scope="module")
async def uji(db, akun):
    for k in ("sales_orders", "shipments", "credit_notes", "sales_returns"):
        await db[k].delete_many({})
    await db.products.insert_many([
        {"id": "p1", "sku": "P1", "name": "Kain Satu", "color": "Navy", "category": "Woven"},
        {"id": "p2", "sku": "P2", "name": "Kain Dua", "color": "Merah", "category": "Batik"}])
    s1, s2 = await akun("sales"), await akun("sales")
    s3 = await akun("sales", entitas=(KANDA,))
    a = await pelanggan(db, nama="Toko A", sales_id=s1["id"], segment="Distributor")
    b = await pelanggan(db, nama="Toko B", sales_id=s2["id"], city="", segment="Wholesale")
    k = await pelanggan(db, nama="Toko K", sales_id=s3["id"], ent=KANDA)
    so1 = await pesanan(db, a, status="shipped", total=1_110_000, ppn_amount=110_000.0, created_at="2026-11-03",
                        items=[_item("p1", 600_000), _item("p2", 400_000)])
    await pesanan(db, b, total=500_000, created_at="2026-11-04", items=[_item("p1", 500_000)],
                  attribution=[(s1["id"], 0.5), (s2["id"], 0.5)])
    await pesanan(db, a, status="cancelled", total=300_000, created_at="2026-11-10", items=[_item("p2", 300_000)])
    await pesanan(db, a, order_type="sample", total=50_000, created_at="2026-11-06", items=[_item("p1", 50_000)])
    await pesanan(db, a, total=800_000, created_at="2026-10-05", items=[_item("p1", 800_000)])
    await pesanan(db, b, total=250_000, created_at="2026-10-31", items=[_item("p2", 250_000)])
    await pesanan(db, a, total=200_000, created_at="2025-11-02", items=[_item("p1", 200_000)])
    await pesanan(db, k, total=900_000, created_at="2026-11-05", items=[_item("p1", 900_000)])
    w = lambda t: {"created_at": f"{t}T03:00:00+00:00", "updated_at": f"{t}T03:00:00+00:00"}   # noqa: E731
    await db.shipments.insert_many([   # satu surat jalan per barang (pola aplikasi)
        {"id": f"shp{n}", "shipment_no": f"SJ-{n}", "order_id": so1["id"], "entity_id": KSC, "product_id": f"p{n}", "qty": 10,
         "status": "shipped", "rolls": [], **w("2026-11-12")} for n in (1, 2)])
    await db.sales_returns.insert_one({"id": "ret1", "number": "RJ-1", "order_id": so1["id"], "entity_id": KSC,
                                       "status": "approved", "approved_at": "2026-11-18T03:00:00+00:00", **w("2026-11-18")})
    await db.credit_notes.insert_one({"id": "cn1", "number": "NK-1", "order_id": so1["id"], "entity_id": KSC,
                                      "status": "posted", "return_id": "ret1", "net_amount": 400_000.0,
                                      "ppn_amount": 44_000.0, "lines": [{"product_id": "p1", "quantity": 2}],
                                      **w("2026-11-18")})
    from services import analytics_facts, incentive_facts
    await analytics_facts.rebuild_facts()
    await incentive_facts.rebuild()
    return {"s1": s1, "s2": s2, "s3": s3, "a": a, "b": b, "so1": so1}


@pytest.fixture(scope="module")
def ambil(klien, uji, kepala_admin):
    async def _ambil(jalur, h=None, kode=200):
        r = await klien.get(f"/api/penjualan/{jalur}", headers=h or kepala_admin)
        assert r.status_code == kode, f"{jalur}: {r.status_code} {r.text[:300]}"
        return r.json() if "json" in r.headers.get("content-type", "") else r
    return _ambil


def _n(k):
    return (k["pesanan"]["nilai"], k["jumlah_pesanan"]["angka"], k["rata_rata"]["nilai"], k["pelanggan_aktif"]["angka"],
            k["terkirim"]["nilai"])


# ── Angka ────────────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_G5A_D1_kartu(ambil):
    d = await ambil(f"ringkasan?{NOV}&banding=tidak")
    assert _n(d["kartu"]) == (1_500_000, 2, 750_000, 2, 600_000)
    laris = d["kartu"]["barang_terlaris"]
    assert (laris["nama"], laris["nilai"], laris["qty"], laris["satuan_qty"]) == ("Kain Satu", 1_100_000, 20, "yard")
    assert "banding" not in d["kartu"]["pesanan"] and d["pembanding"] is None
    assert {x["kunci"]: (x["jumlah"], x["nilai"]) for x in d["tidak_dihitung"]} == {
        "batal": (1, 300_000), "sample": (1, 50_000)}
    assert {x["kunci"]: x["nilai"] for x in d["isi_terkirim"]} == {"kirim": 1_000_000, "retur": -400_000}
    assert d["data"]["siap"] is True and d["bisa_unduh"] is True


@pytest.mark.parametrize("cara,dari,sampai,nilai,pct", [
    ("bulan_lalu", "2026-10-01", "2026-10-30", 800_000, 87.5),       # jumlah hari sama: 31 Okt tidak ikut
    ("sebelumnya", "2026-10-02", "2026-10-31", 1_050_000, 42.9),
    ("tahun_lalu", "2025-11-01", "2025-11-30", 200_000, 650.0),
])
async def test_G5A_D2_pembanding(ambil, cara, dari, sampai, nilai, pct):
    d = await ambil(f"ringkasan?{NOV}&banding={cara}")
    assert (d["pembanding"]["dari"], d["pembanding"]["sampai"]) == (dari, sampai)
    k = d["kartu"]["pesanan"]
    assert (k["banding"], k["selisih"], k["pct"]) == (nilai, 1_500_000 - nilai, pct)
    # garis grafik memakai rentang yang sama dan jumlahnya = kartunya, untuk setiap butir
    for butir in ("hari", "minggu", "bulan"):
        t = await ambil(f"tren?{NOV}&banding={cara}&butir={butir}")
        assert t["jumlah"] == {"nilai": 1_500_000, "banding": nilai}, butir
        assert round(sum(x["nilai"] or 0 for x in t["titik"]), 2) == 1_500_000
        assert round(sum(x["banding"] or 0 for x in t["titik"]), 2) == nilai


async def test_G5A_D3_titik_harian_sejajar(ambil):
    t = await ambil(f"tren?{NOV}&banding=bulan_lalu&butir=hari")
    assert len(t["titik"]) == 30
    tiga, lima = t["titik"][2], t["titik"][4]
    assert (tiga["dari"], tiga["nilai"], tiga["banding"]) == ("2026-11-03", 1_000_000, 0)
    assert (lima["nilai"], lima["banding"], lima["label_banding"]) == (0, 800_000, "Sen, 5 Okt 2026")
    j = await ambil(f"tren?{NOV}&banding=tidak&ukuran=jumlah_pesanan&butir=bulan")
    assert [x["angka"] for x in j["titik"]] == [2]
    r = await ambil(f"tren?{NOV}&banding=tidak&ukuran=terkirim&butir=hari")
    assert {x["dari"]: x["nilai"] for x in r["titik"] if x["nilai"]} == {"2026-11-12": 1_000_000, "2026-11-18": -400_000}


@pytest.mark.parametrize("belah,harap", [
    ("pelanggan", {"Toko A": (1_000_000, 600_000, 1), "Toko B": (500_000, 0, 1)}),
    ("barang", {"Kain Satu": (1_100_000, 200_000, 2), "Kain Dua": (400_000, 400_000, 1)}),
    ("kategori", {"Woven": (1_100_000, 200_000, 2), "Batik": (400_000, 400_000, 1)}),
    ("warna", {"Navy": (1_100_000, 200_000, 2), "Merah": (400_000, 400_000, 1)}),
    ("kota", {"Bandung": (1_000_000, 600_000, 1), "Tanpa kota": (500_000, 0, 1)}),
    ("saluran", {"Distributor": (1_000_000, 600_000, 1), "Wholesale": (500_000, 0, 1)}),
    ("sales", {"s1": (1_250_000, 600_000, 2), "s2": (250_000, 0, 1)}),
])
async def test_G5A_D4_belahan_berjumlah_sama(ambil, uji, belah, harap):
    d = await ambil(f"rincian?{NOV}&banding=tidak&belah={belah}")
    nama = {uji["s1"]["name"]: "s1", uji["s2"]["name"]: "s2"}
    dapat = {nama.get(r["nama"], r["nama"]): (r["pesanan"], r["terkirim"], r["jumlah_pesanan"]) for r in d["items"]}
    assert dapat == harap
    # jumlah belahan = kartunya, untuk kedua angka, apa pun cara membelahnya
    assert (d["jumlah"]["pesanan"], d["jumlah"]["terkirim"]) == (1_500_000, 600_000)
    assert [r["pesanan"] for r in d["items"]] == sorted((r["pesanan"] for r in d["items"]), reverse=True)


async def test_G5A_D5_saringan_mempersempit_semua_bagian(ambil, uji):
    q = f"{NOV}&banding=tidak&warna=Navy&pelanggan={uji['a']['id']}"
    assert _n((await ambil(f"ringkasan?{q}"))["kartu"])[:4] == (600_000, 1, 600_000, 1)
    assert (await ambil(f"tren?{q}"))["jumlah"]["nilai"] == 600_000
    assert (await ambil(f"rincian?{q}&belah=barang"))["jumlah"]["pesanan"] == 600_000
    d = await ambil(f"dokumen?{q}")
    assert (d["total"], d["jumlah_nilai"], d["items"][0]["nilai"]) == (1, 600_000, 600_000)
    dua = await ambil(f"ringkasan?{NOV}&banding=tidak&pelanggan={uji['a']['id']}&pelanggan={uji['b']['id']}")
    assert dua["kartu"]["pesanan"]["nilai"] == 1_500_000
    kosong = await ambil(f"ringkasan?{NOV}&banding=tidak&kota=__kosong__")
    assert kosong["kartu"]["pesanan"]["nilai"] == 500_000


async def test_G5A_D6_dokumen_pembentuk_angka(ambil):
    d = await ambil(f"dokumen?{NOV}&sort=nilai&page_size=20")
    assert (d["total"], d["jumlah_nilai"]) == (2, 1_500_000)
    assert [x["nilai"] for x in d["items"]] == [500_000, 1_000_000] and d["items"][1]["status_label"]
    t = await ambil(f"dokumen?{NOV}&ukuran=terkirim&sort=tanggal")
    assert [(x["jenis_label"], x["nomor"], x["nilai"]) for x in t["items"]] == [
        ("Pengiriman", "SJ-2", 400_000), ("Pengiriman", "SJ-1", 600_000), ("Retur", "NK-1", -400_000)]
    b = await ambil(f"dokumen?{NOV}&sebab=batal")
    assert (b["total"], b["jumlah_nilai"]) == (1, 300_000)
    cari = await ambil(f"dokumen?{NOV}&q=Toko%20B")
    assert (cari["total"], cari["jumlah_nilai"]) == (1, 500_000)
    # cari memakai barang: nilai pesanan tetap utuh, bukan hanya baris yang cocok
    assert (await ambil(f"dokumen?{NOV}&q=P2"))["jumlah_nilai"] == 1_000_000


async def test_G5A_D7_opsi(ambil):
    assert [x["label"] for x in (await ambil("opsi?jenis=kota"))["items"]] == ["Bandung", "Tanpa kota"]
    assert [x["label"] for x in (await ambil("opsi?jenis=warna&q=nav"))["items"]] == ["Navy"]
    assert [x["label"] for x in (await ambil("opsi?jenis=pelanggan&q=toko"))["items"]] == ["Toko A", "Toko B"]
    assert [x["label"] for x in (await ambil("opsi?jenis=barang&q=p2"))["items"]] == ["Kain Dua"]


@pytest.mark.parametrize("q,kata", [
    ("periode=bebas", "tanggal awal"), ("periode=bebas&dari=2026-11-30&sampai=2026-11-01", "lebih awal"),
    ("periode=bebas&dari=30-11-2026", "tidak terbaca"), ("periode=ngawur", "tidak dikenal"),
    ("periode=bebas&dari=2026-01-01&sampai=2026-06-30&banding=bulan_lalu", "satu bulan"),
])
async def test_G5A_D8_pilihan_salah_dijelaskan(ambil, q, kata):
    assert kata in (await ambil(f"ringkasan?{q}", kode=422))["detail"]


# ── PT, cakupan peran, izin ──────────────────────────────────────────────────────────────────────────────────────────
async def test_G5A_A1_semua_pt(ambil):
    d = await ambil(f"ringkasan?{NOV}&banding=tidak&entity_id=all")
    assert d["kartu"]["pesanan"]["nilai"] == 2_400_000 and len(d["pt"]) > 1
    r = await ambil(f"rincian?{NOV}&banding=tidak&entity_id=all&belah=pt")
    assert sorted(x["pesanan"] for x in r["items"]) == [900_000, 1_500_000]


async def test_G5A_A2_sales_hanya_bagiannya(ambil, uji, sesi):
    h1, h2 = await sesi(uji["s1"]), await sesi(uji["s2"])
    d1, d2 = await ambil(f"ringkasan?{NOV}&banding=tidak", h1), await ambil(f"ringkasan?{NOV}&banding=tidak", h2)
    assert (_n(d1["kartu"])[0], _n(d2["kartu"])[0]) == (1_250_000, 250_000)
    assert d1["cakupan"]["milik_sendiri"] is True
    # menyebut sales lain di saringan tidak memperluas apa pun, di semua bagian
    for jalur, h in (("ringkasan", h2), ("tren", h2), ("rincian", h2), ("dokumen", h2)):
        d = await ambil(f"{jalur}?{NOV}&banding=tidak&sales={uji['s1']['id']}", h)
        assert "1000000" not in str(d) and "1250000" not in str(d), jalur
    assert (await ambil(f"dokumen?{NOV}", h2))["jumlah_nilai"] == 250_000
    assert [x["label"] for x in (await ambil("opsi?jenis=pelanggan", h2))["items"]] == ["Toko B"]
    assert [x["value"] for x in (await ambil("opsi?jenis=sales", h2))["items"]] == [uji["s2"]["id"]]
    await ambil(f"ringkasan?{NOV}&entity_id={KANDA}", h2, kode=403)


async def test_G5A_A3_izin_peran_kustom(klien, ambil, uji, akun, sesi, peran_tanpa_acuan):
    tanpa = await sesi(await akun(await peran_tanpa_acuan({"order": ["view"], "reports": ["view"]})))
    lihat = await sesi(await akun(await peran_tanpa_acuan({"sales_dashboard": ["view"], "nominal": ["harga_jual"]})))
    unduh = await sesi(await akun(await peran_tanpa_acuan({"sales_dashboard": ["view", "export"], "nominal": ["harga_jual"]})))
    for jalur in ("ringkasan", "tren", "rincian", "dokumen", "opsi?jenis=kota", "unduh"):
        await ambil(jalur, tanpa, kode=403)
    d = await ambil(f"ringkasan?{NOV}&banding=tidak", lihat)
    assert d["bisa_unduh"] is False
    await ambil(f"unduh?{NOV}", lihat, kode=403)
    r = await klien.get(f"/api/penjualan/unduh?{NOV}", headers=unduh)
    assert r.status_code == 200, r.text[:200]
    for peran, kode in (("admin", 200), ("manager", 200), ("finance", 200), ("sales", 200), ("sales_admin", 200),
                        ("warehouse", 403), ("md", 403)):
        await ambil(f"ringkasan?{NOV}", await sesi(await akun(peran)), kode=kode)


async def test_G5A_A4_nominal_tersembunyi(klien, ambil, uji, akun, sesi, peran_tanpa_acuan):
    h = await sesi(await akun(await peran_tanpa_acuan({"sales_dashboard": ["view", "export"], "nominal": []})))
    bocor = ("1500000", "1.500.000", "1000000", "1.000.000", "500000", "500.000", "1100000", "600000", "87.5", "73.3")
    d = await ambil(f"ringkasan?{NOV}&banding=bulan_lalu", h)
    assert d["nominal_tampil"] is False and d["kartu"]["jumlah_pesanan"]["angka"] == 2
    t = await ambil(f"tren?{NOV}&banding=bulan_lalu&ukuran=pesanan", h)
    assert t["ukuran"] == "jumlah_pesanan" and t["jumlah"]["angka"] == 2
    r = await ambil(f"rincian?{NOV}&banding=bulan_lalu&belah=barang&sort=-pesanan", h)
    assert r["sort"] == "-jumlah_pesanan"
    o = await ambil(f"dokumen?{NOV}&sort=-nilai", h)
    assert o["total"] == 2 and [x["tanggal"] for x in o["items"]] == ["2026-11-04", "2026-11-03"]
    for nama, isi in (("ringkasan", d), ("tren", t), ("rincian", r), ("dokumen", o)):
        assert not [b for b in bocor if b in str(isi)], nama
    x = await klien.get(f"/api/penjualan/unduh?{NOV}&format=xlsx&banding=bulan_lalu", headers=h)
    from openpyxl import load_workbook
    sel = [str(c) for ws in load_workbook(io.BytesIO(x.content)) for row in ws.iter_rows(values_only=True) for c in row]
    assert not [b for b in bocor if any(b in c for c in sel)]
    assert any("tidak ditampilkan" in c for c in sel)


# ── Unduhan ──────────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_G5A_U1_excel_sama_dengan_layar(klien, db, kepala_admin, uji):
    r = await klien.get(f"/api/penjualan/unduh?{NOV}&banding=bulan_lalu&belah=barang&warna=Navy", headers=kepala_admin)
    assert r.status_code == 200 and "laporan-penjualan-2026-11-01-sd-2026-11-30.xlsx" in r.headers["content-disposition"]
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(r.content))
    assert wb.sheetnames == ["Ringkasan", "Tren", "Per Barang", "Per Pelanggan", "Per Kota", "Per Sales", "Pesanan",
                             "Pengiriman dan retur"]
    ringkas = [list(x) for x in wb["Ringkasan"].iter_rows(values_only=True)]
    kepala = {x[0]: x[1] for x in ringkas if x and x[0]}
    assert kepala["Periode"] == "1 Nov 2026 – 30 Nov 2026" and kepala["Warna"] == "Navy"
    assert ringkas[0][0]   # nama PT di kepala
    assert (kepala["Pesanan"], kepala["Jumlah pesanan"]) == (1_100_000, 2)
    for lembar in ("Per Barang", "Per Pelanggan", "Per Kota", "Per Sales", "Pesanan"):
        rows = [list(x) for x in wb[lembar].iter_rows(values_only=True)]
        kol = rows[0].index("Nilai" if lembar == "Pesanan" else "Pesanan")
        assert rows[-1][0] == "Jumlah" and rows[-1][kol] == 1_100_000 == sum(x[kol] for x in rows[1:-1]), lembar
    assert await db.audit_logs.count_documents({"action": "export.sales_dashboard"}) >= 1


async def test_G5A_U3_unduh_satu_daftar(klien, kepala_admin, uji):
    """Tombol Unduh di bawah tabel rincian dan daftar dokumen: hanya daftar itu, dengan pencarian yang sama."""
    from openpyxl import load_workbook
    r = await klien.get(f"/api/penjualan/unduh?{NOV}&hanya=rincian&belah=pelanggan&q=Toko A", headers=kepala_admin)
    wb = load_workbook(io.BytesIO(r.content))
    assert wb.sheetnames == ["Ringkasan", "Per Pelanggan"]
    assert [x[0] for x in wb["Per Pelanggan"].iter_rows(values_only=True)][1:] == ["Toko A", "Jumlah"]
    assert ("Dicari", "Toko A") in [x[:2] for x in wb["Ringkasan"].iter_rows(values_only=True)]
    for ukuran, lembar in (("pesanan", "Pesanan"), ("terkirim", "Pengiriman dan retur")):
        r = await klien.get(f"/api/penjualan/unduh?{NOV}&hanya=dokumen&ukuran={ukuran}", headers=kepala_admin)
        wb = load_workbook(io.BytesIO(r.content))
        assert wb.sheetnames == ["Ringkasan", lembar]
        layar = (await klien.get(f"/api/penjualan/dokumen?{NOV}&ukuran={ukuran}", headers=kepala_admin)).json()
        rows = [list(x) for x in wb[lembar].iter_rows(values_only=True)]
        assert len(rows) == layar["total"] + 2 and rows[-1][-1] == layar["jumlah_nilai"]
    for salah in ("hanya=lain", "hanya=rincian&format=pdf"):
        assert (await klien.get(f"/api/penjualan/unduh?{NOV}&{salah}", headers=kepala_admin)).status_code == 422


async def test_G5A_U2_pdf_berkop(klien, db, kepala_admin, monkeypatch):
    from services import pdf_engine
    tangkap = {}

    def _pdf(html):
        tangkap["html"] = html
        return b"%PDF-uji", "uji"
    monkeypatch.setattr(pdf_engine, "render_pdf", _pdf)
    r = await klien.get(f"/api/penjualan/unduh?{NOV}&format=pdf&banding=bulan_lalu&belah=pelanggan", headers=kepala_admin)
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf", r.text[:300]
    from services import pdf_service
    h = tangkap["html"]
    for teks in ((await pdf_service.get_branding(KSC))["company_name"], "Laporan Penjualan", "1 Nov 2026 – 30 Nov 2026",
                 "Rp 1.500.000", "Rp 800.000", "+87,5%", "Toko A", "Toko B", "data:image/svg+xml", "Batal"):
        assert teks in h, teks
    assert "No. <b>" not in h


async def test_G5A_U4_nama_saringan_tidak_membocorkan(klien, uji, sesi):
    """Isian saringan datang dari alamat: nama toko milik sales lain tidak boleh keluar lewat kepala unduhan."""
    from openpyxl import load_workbook
    r = await klien.get(f"/api/penjualan/unduh?{NOV}&pelanggan={uji['a']['id']}", headers=await sesi(uji["s2"]))
    teks = str([x for ws in load_workbook(io.BytesIO(r.content)) for x in ws.iter_rows(values_only=True)])
    assert r.status_code == 200 and "tidak ditemukan" in teks and "Toko A" not in teks


async def test_G5A_D9_pesanan_baru_langsung_ikut_di_semua_bagian(ambil, db, uji):
    from core_utils import now_iso
    await pesanan(db, uji["a"], total=70_000, created_at="2024-05-02", updated_at=now_iso(), items=[_item("p1", 70_000)])
    mei = "periode=bebas&dari=2024-05-01&sampai=2024-05-31&banding=tidak"
    for jalur, isi in (("tren", lambda d: d["jumlah"]["nilai"]), ("rincian", lambda d: d["jumlah"]["pesanan"]),
                       ("dokumen", lambda d: d["jumlah_nilai"]), ("ringkasan", lambda d: d["kartu"]["pesanan"]["nilai"])):
        await db.fact_sales_lines.delete_many({"date_wib": "2024-05-02"})
        await db.ai_fact_state.update_many({}, {"$set": {"last_sync_at": "2024-01-01T00:00:00+00:00"}})
        assert isi(await ambil(f"{jalur}?{mei}")) == 70_000, jalur
