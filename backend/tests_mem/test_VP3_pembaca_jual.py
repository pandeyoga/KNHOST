"""VP-3 — semua yang menampilkan barang untuk dijual: warna dari dua pemasok tampil SATU kali bagi sales, versinya disebut dengan nomor, dan
nama pemasok tidak pernah ikut. Pengganti retur memakai versi yang sama dengan barang yang diretur.

    python -m pytest backend/tests_mem/test_VP3_pembaca_jual.py -n 0 -q
"""
from __future__ import annotations

import json

import pytest

from pembantu_bsk import uid
from pembantu_vp3 import KSC, PEMASOK, SETUJU, baris, pesan, so, toko, warna

pytestmark = pytest.mark.anyio


@pytest.fixture(scope="module")
async def h(sesi):
    return await sesi("admin@kainnusantara.id")


@pytest.fixture(scope="module")
async def sales(akun, sesi):
    return await sesi(await akun("sales"))


def _bersih(r):
    assert r.status_code == 200, r.text
    assert not any(n in r.text for n in PEMASOK) and "sup_1" not in r.text and "sup_2" not in r.text, r.text[:400]
    return r.json()


async def test_katalog_menandai_versi_dan_yang_satu_pemasok_tetap(klien, db, h, sales):
    a, b = await warna(db, v1=80, v2=45)
    (c,) = await warna(db, v1=10)
    for jalan in ("/api/products/katalog", "/api/products"):
        rows = _bersih(await klien.get(jalan, headers=sales, params={"ids": f"{a},{b},{c}", "per": "barang", "page": 1, "page_size": 20}))["items"]
        per = {p["id"]: p for p in rows}
        assert per[a]["versi_warna"] == {"nomor": 1, "jumlah": 2} and per[b]["versi_warna"] == {"nomor": 2, "jumlah": 2}, jalan
        assert "versi_warna" not in per[c], jalan
        assert per[a]["kelompok_jual"] == per[b]["kelompok_jual"] and "grade" not in per[a]
    r = _bersih(await klien.get("/api/products/katalog", headers=sales, params={"ids": f"{a},{b},{c}"}))
    assert (r["total"], r["total_varian"]) == (2, 2), "dua versi satu warna dihitung satu varian, sama dengan kartunya"
    await db.products.update_one({"id": b}, {"$set": {"status": "inactive"}})
    rows = _bersih(await klien.get("/api/products/katalog", headers=sales, params={"ids": a, "per": "barang"}))["items"]
    assert "versi_warna" not in rows[0], "versi yang sudah tidak dipakai bukan pilihan lagi"


async def test_deretan_kasir_satu_kartu_per_warna(klien, db, h, sales):
    a, b = await warna(db, v1=80, v2=45)
    (c,) = await warna(db, v1=30)
    kat = {"category": uid("kat"), "design_code": uid("ds")}
    await db.products.update_many({"id": {"$in": [a, b, c]}}, {"$set": kat})
    cus = await toko(db, shared_walk_in=True)
    await db.sales_orders.insert_many([
        {"id": uid("so"), "customer_id": cus["id"], "entity_id": KSC, "status": "delivered", "created_at": f"2026-12-0{i + 1}T00:00:00+00:00",
         "items": [{"product_id": p, "quantity": 5, "unit": "yard"} for p in isi]} for i, isi in enumerate(([a, b], [a, b, c], [b]))])
    sering = _bersih(await klien.get("/api/sales-orders/frequent-products", headers=sales, params={"customer_id": cus["id"]}))
    assert [p["id"] for p in sering] == [b, c] and sering[0]["versi_warna"]["jumlah"] == 2
    bareng = _bersih(await klien.get("/api/pos/frequently-bought-together", headers=sales, params={"product_id": a, "entity_id": KSC}))
    assert [p["product_id"] for p in bareng] == [c], "versi lain dari barang yang sama bukan barang pelengkap"
    ganti = _bersih(await klien.get("/api/pos/substitutes", headers=sales, params={"product_id": a, "entity_id": KSC, "limit": 20}))
    assert b not in [p["product_id"] for p in ganti] and c in [p["product_id"] for p in ganti]
    d, e = await warna(db, v1=5, v2=9)
    await db.products.update_many({"id": {"$in": [d, e]}}, {"$set": kat})
    cocok = _bersih(await klien.get("/api/pos/recommendations", headers=sales, params={"customer_id": cus["id"], "entity_id": KSC, "limit": 20}))
    assert [p["product_id"] for p in cocok if p["product_id"] in (d, e)] == [e] and not {a, b} & {p["product_id"] for p in cocok}


async def test_ekatalog_satu_warna(db):
    from services import ekatalog_barang as eb
    a, b = await warna(db, v1=0, v2=45)
    ps = [p async for p in db.products.find({"id": {"$in": [a, b]}}, {"_id": 0})]
    ps[1]["color"] = "MERAH-CABAI"             # nama warna yang diketik pemasok kedua sedikit berbeda
    ((nama, isi),) = eb._warna_unik(ps, {})
    assert nama == "MERAH CABAI" and {p["id"] for p in isi} == {a, b}
    assert eb._stok_warna(isi, await eb.stok_teks([a, b])) == eb.TERSEDIA


async def test_katalog_sample_satu_potong_per_warna(db):
    from services import sample_sale_service as smp
    a, b = await warna(db, v1=5, v2=45)
    p = await db.products.find_one({"id": a})
    (c,) = await warna(db, artikel=p["template_id"], nomor=2, v1=30)
    wh = f"wh_bsk_{KSC}"
    asli = smp.warehouses_for

    async def _wh(_jenis):
        return [wh]
    smp.warehouses_for = _wh
    try:
        k = await smp.build_catalogue(p["template_id"], KSC, c)
        assert {x["product_id"] for x in k["base"]} == {b, c} and k["colors_total"] == 2, "versi yang bahannya paling banyak"
        k = await smp.build_catalogue(p["template_id"], KSC, a)
        assert {x["product_id"] for x in k["base"]} == {a, c}, "warna soft yang dipilih orang menentukan versinya"
    finally:
        smp.warehouses_for = asli


async def test_sales_tanpa_mutu_dua_pemasok_dua_mutu_tetap_dua_versi(klien, db, h, sales):
    """Bagi yang tidak melihat mutu, warna yang sama dari pemasok lain tetap versi lain walau mutunya berbeda."""
    (a,) = await warna(db, v1=80)
    p = await db.products.find_one({"id": a})
    (b,) = await warna(db, artikel=p["template_id"], mutu="B", v2=80)
    cus = await toko(db, shared_walk_in=True)
    r = await pesan(klien, sales, cus, baris(a, 50), baris(b, 50))
    assert r.status_code == 409 and r.json()["detail"]["code"] == "VERSI_CAMPUR", r.text
    o = await so(db, await pesan(klien, sales, cus, baris(a, 50), baris(b, 50), versi_choice="approved_mix", versi_approval=SETUJU))
    assert o["versi_approvals"][0]["versi"] == [1, 2]
    d = _bersih(await klien.post("/api/sales-orders/preview-versi", headers=sales, json={"customer_id": cus["id"], "entity_id": KSC, "items": [baris(a, 100)]}))
    assert [v["versi"] for v in d["lines"][0]["versions"]] == [1, 2] and "|" not in d["lines"][0]["key"]


async def test_pilihan_warna_di_ubah_pesanan_menyebut_versi(klien, db, h, sales, akun, sesi):
    a, b = await warna(db, v1=80, v2=45)
    o = await so(db, await pesan(klien, h, await toko(db), baris(a, 10)))
    k = await klien.get(f"/api/sales-orders/{o['id']}/change-context", headers=h)
    assert k.status_code == 200
    assert [(v["id"], v["versi_warna"]["nomor"]) for v in k.json()["variants"][a]] == [(b, 2)]


# ── pengganti retur ─────────────────────────────────────────────────────────────────────────────────────────────────
async def test_pengganti_retur_memakai_versi_yang_sama(klien, db, h):
    from request_context import set_actor  # noqa: F401 — pastikan modulnya ada
    from schemas import SalesOrderCreate
    from services import versi_warna
    from services.customer_order_guard import PENGGANTI_RETUR, pesanan_lanjutan
    a, b = await warna(db, v1=10, v2=500)
    cus = await toko(db)
    adm = await db.users.find_one({"email": "admin@kainnusantara.id"}, {"_id": 0})

    async def lanjutan(*items, asal=None, **kw):
        p = SalesOrderCreate(customer_id=cus["id"], entity_id=KSC, items=list(items), **kw)
        with pesanan_lanjutan(PENGGANTI_RETUR, {}):
            return p, await versi_warna.gerbang(p, customer=cus, entity_id=KSC, actor=adm, tetap=True, asal=asal)
    p, v = await lanjutan(baris(a, 40))
    assert [(i.product_id, i.quantity) for i in p.items] == [(a, 40)] and not v.setuju, "versi yang diretur tidak diganti dan tidak ditanyakan"
    asal = {"number": "SO-1", "versi_approvals": [{"jenis": "campur", "approved_by": SETUJU["approved_by"], "product_ids": [a, b]}]}
    p, v = await lanjutan(baris(a, 5), baris(b, 5), asal=asal)
    assert v.setuju[0]["approved_by"] == SETUJU["approved_by"] and v.setuju[0]["note"] == "Dari pesanan SO-1" and v.setuju[0]["source"] == "lanjutan"
    # warna demi warna: persetujuan warna lain, yang diganti, dan yang sudah dicabut bukan persetujuan warna ini
    lain = [{"jenis": "campur", "approved_by": "Orang Lain", "product_ids": ["x", "y"]}, {"jenis": "ganti", "approved_by": "Pak Ganti", "product_ids": [a, b]}]
    assert (await lanjutan(baris(a, 5), baris(b, 5), asal={**asal, "versi_approvals": [*asal["versi_approvals"], *lain]}))[1].setuju[0]["approved_by"] == SETUJU["approved_by"]
    dicabut = [{**asal["versi_approvals"][0], "dicabut": {"by": "Sales", "at": "2026-12-28"}}, *lain]
    assert not (await lanjutan(baris(a, 5), baris(b, 5), asal={**asal, "versi_approvals": dicabut}))[1].setuju, "yang dicabut tidak diwarisi: versinya ditahan"


# ── barang keluar tanpa pesanan ─────────────────────────────────────────────────────────────────────────────────────
async def test_barang_keluar_manual_mengingatkan_versi_yang_tercampur(db):
    from services.manual_issue_service import aturan_lot
    a, b = await warna(db, v1=[20, 20], v2=20)
    rol = {p: [r["id"] async for r in db.inventory_rolls.find({"product_id": p})] for p in (a, b)}
    bebas, utama = await toko(db), await toko(db, "prefer_single")
    assert await aturan_lot(KSC, bebas["id"], rol[a]) == {"pesan": "", "tolak": False}
    for cus in (bebas, utama):
        x = await aturan_lot(KSC, cus["id"], rol[a] + rol[b])
        assert "lebih dari satu versi warna" in x["pesan"] and not x["tolak"] and not any(n in x["pesan"] for n in PEMASOK)
    assert "versi" not in (await aturan_lot(KSC, "", rol[a] + rol[b]))["pesan"]


async def test_pesanan_lanjutan_tanpa_nama_penyetuju_tidak_dikarang(klien, db, h):
    """Pesanan khusus yang dijadikan pesanan jual dan memuat dua versi: toko belum pernah ditanya → tidak ada persetujuan, versinya ditahan."""
    from schemas import SalesOrderCreate
    from services import versi_warna
    a, b = await warna(db, v1=50, v2=50)
    cus = await toko(db)
    adm = await db.users.find_one({"email": "admin@kainnusantara.id"}, {"_id": 0})
    p = SalesOrderCreate(customer_id=cus["id"], entity_id=KSC, items=[baris(a, 5), baris(b, 5)])
    v = await versi_warna.gerbang(p, customer=cus, entity_id=KSC, actor=adm, tetap=True)
    assert v.setuju == [] and v.isi_pesanan() == {}, "persetujuan toko tidak boleh dikarang"
    # di datanya: ditahan di surat jalan, boleh dicatat sesudahnya, dan pemeriksa data hanya mengeluh bila sudah terlanjur dikirim
    from fastapi import HTTPException
    o = {"id": "so_vp3_od", "number": "SO-VP3-OD", "entity_id": KSC, "customer_id": cus["id"], "status": "confirmed", "source_special_order_id": "od_1", "order_type": "regular",
         "items": [{"product_id": x, "quantity": 5, "base_quantity": 5, "reserved_qty": 5, "versi_warna": n} for n, x in ((1, a), (2, b))]}
    await db.sales_orders.insert_one(dict(o))
    keluhan = lambda xs: [x for x in xs if o["number"] in x]  # noqa: E731
    assert (await versi_warna.keadaan(o))["held"] and not keluhan(await versi_warna.periksa_data())
    with pytest.raises(HTTPException) as e:
        await versi_warna.pastikan_kirim(o["id"], [a])
    assert e.value.detail["code"] == "VERSI_DITAHAN" and "Minta sales" in e.value.detail["message"]
    await db.shipments.insert_one({"id": "shp_vp3_od", "order_id": o["id"], "product_id": a, "status": "dispatched"})
    assert keluhan(await versi_warna.periksa_data())


async def test_mutu_tidak_terbaca_lewat_kalimat_versi(klien, db, h, sales, akun, sesi):
    """Sales tidak melihat mutu: kalimat bebas (pertanyaan, panel, tahanan, kabar, tugas gudang) menyebut warnanya, bukan nama barang yang berakhiran mutunya."""
    from services import field_visibility as fv
    from services import versi_warna
    from services.alert_ops_service import notify_backorder_ready
    nama = f"Kain Mutu {uid('n')[-5:]} MERAH CABAI AZ"
    a, b = await warna(db, v1=80, v2=45, mutu="AZ", nama=nama[:-3])
    await db.products.update_many({"id": {"$in": [a, b]}}, {"$set": {"name": nama}})   # nama artikelnya sendiri tidak pernah berakhiran mutu
    cus = await toko(db, shared_walk_in=True)

    def bersih(x):
        t = x if isinstance(x, str) else json.dumps(x, ensure_ascii=False)
        assert "CABAI AZ" not in t, t[:600]
        return x
    r = await pesan(klien, sales, cus, baris(a, 100))
    assert r.status_code == 409 and "MERAH CABAI 100" in bersih(r.json())["detail"]["message"]
    bersih((await klien.post("/api/sales-orders/preview-versi", headers=sales, json={"customer_id": cus["id"], "entity_id": KSC, "items": [baris(a, 100)]})).json())
    o = await so(db, await pesan(klien, sales, cus, baris(a, 100), versi_choice="approved_mix", versi_approval=SETUJU))
    bersih([o["versi_approvals"], [t for t in o.get("timeline") or [] if t.get("type") == "versi_warna"]])
    bersih((await klien.get(f"/api/sales-orders/{o['id']}/versi", headers=sales)).json())
    r = await klien.post(f"/api/sales-orders/{o['id']}/versi-approval/{o['versi_approvals'][0]['id']}/cabut", headers=sales, json={"reason": "toko menolak"})
    assert r.status_code == 200, r.text
    bersih(r.json())
    p = await so(db, await pesan(klien, sales, cus, baris(b, 60), versi_choice="split", allow_backorder=True))
    r = await klien.post(f"/api/sales-orders/{p['id']}/change-preview", headers=sales, json={"lines": [{"product_id": b, "replace_with": a}], "versi_approval": SETUJU})
    assert r.status_code == 200 and "(versi 1)" in r.json()["lines"][0]["to_product_name"], r.text
    bersih([{k: x.get(k) for k in ("product_name", "to_product_name")} for x in [*r.json()["lines"], *r.json()["stock"]["lines"]]])
    await notify_backorder_ready(p, b, kind="versi", qty=15, pengganti={"product_id": a, "siap": 20})
    kabar = await db.notifications.find({"title": {"$regex": p["number"]}}, {"_id": 0, "body": 1}).to_list(None)
    assert kabar and bersih([k["body"] for k in kabar])
    # tugas gudang: akhiran "(versi 1)" tidak boleh menggagalkan pembuangan mutu bagi yang tidak melihatnya
    t = [{"order_id": p["id"], "product_id": b, "product_name": nama, "grade": "AZ"}]
    await versi_warna.tandai_tugas(t)
    assert t[0]["product_name"] == f"{nama} (versi 2)"
    await fv.ensure_product_grades(t, {"grade"})
    assert fv.redact(t, {"grade"})[0]["product_name"] == f"{nama[:-3]} (versi 2)"


async def test_mutu_tidak_terbaca_di_berkas_cetak(db):
    """Halaman cetak dan unduhan disaring dengan mencocokkan nama barang utuh; "(versi 1)" di belakangnya tidak boleh meloloskan mutunya."""
    from services import samar_berkas
    nama = f"Kain Cetak {uid('n')[-5:]} MERAH CABAI AZ"
    a, _b = await warna(db, v1=5, v2=5, mutu="AZ", nama=nama[:-3])
    await db.products.update_one({"id": a}, {"$set": {"name": nama}})
    html = f"<html><body><table><tr><td>{nama} (versi 1)</td><td>{nama}</td></tr></table></body></html>"
    keluar = (await samar_berkas.samarkan(html.encode(), "text/html; charset=utf-8", {"grade", "lot"})).decode()
    assert "CABAI AZ" not in keluar and f"{nama[:-3]} (versi 1)" in keluar, keluar
    assert (await samar_berkas.samarkan(html.encode(), "text/html; charset=utf-8", {"supplier"})).decode() == html
