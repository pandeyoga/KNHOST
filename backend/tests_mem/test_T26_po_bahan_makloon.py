"""T-26 lanjutan — PO bahan order makloon "Beli + Proses".

Dulu PO yang gagal dibuat hanya masuk catatan server: ordernya tetap tersimpan, jawabannya 200, dan tidak ada yang tahu bahannya belum
dipesan. Sekarang isiannya diperiksa sebelum order disimpan; yang tetap gagal sesudahnya bertanda di daftar, rincian, dan meja, dan bisa
dibuat lagi. Server mati di antara order dan PO-nya diteruskan tanpa PO ganda. (Dua klik di MongoDB asli:
`tests/test_bp_T26_po_bahan_dua_klik_mongo.py`.)"""
from datetime import datetime, timedelta, timezone

import pytest

from core_utils import now_iso
from pembantu_g1h import KSC, buat_dunia, pesanan, realisasi, spk_pesanan, tanpa_rujukan_roll, uid, warna
from test_G2F_stok_wip_mitra import filter_larik
from test_GB_G1H_order_menunggu import _isi, _lihat, _putus
from test_GB_G1H_persetujuan import JT, _aturan, orang  # noqa: F401

pytestmark = pytest.mark.anyio


class Mati(BaseException):
    """Proses mati: bukan `Exception`, jadi tidak ada penanganan galat yang sempat berjalan."""


@pytest.fixture
async def d(db):
    d = await buat_dunia(db, harga_bahan=20000)
    d["sup"] = uid("sup")
    await db.suppliers.insert_one({"id": d["sup"], "name": "Pemasok Bahan", "entity_id": KSC, "status": "active", "kind": "goods"})
    return d


@pytest.fixture(autouse=True)
async def _batas(orang):  # noqa: F811
    await _aturan("purchase_requisition", (900 * JT, [orang["satu"]]))
    with filter_larik():
        yield


async def _beli(db, d, qty=100, **lain):
    return await _isi(db, d, await warna(db, d, tarif=9000), qty, **{"mode": "buy_process", "supplier_id": d["sup"], "supplier_name": "Pemasok Bahan",
                                                                    "material_price": 21000, **lain})


async def _buat(klien, h, isi):
    return await klien.post("/api/makloon-orders", headers=h, json=isi)


async def _lagi(klien, h, mko_id, **isi):
    return await klien.post(f"/api/makloon-orders/{mko_id}/material-po", headers=h, json=isi)


async def _po(db, d):
    return await db.purchase_orders.find({"items.product_id": d["m"]}, {"_id": 0}).to_list(10)


async def _harga_terakhir(db, d, harga):
    await db.supplier_items.insert_one({"id": uid("si"), "supplier_id": d["sup"], "product_id": d["m"], "supplier_sku": "PB-1", "supplier_uom": "yard", "conv_factor": 1,
                                        "base_unit": "yard", "last_price": harga, "status": "active", "entity_id": KSC, "created_at": now_iso()})


def _gagalkan(monkeypatch, galat):
    """Pemeriksaan di muka lolos, tetapi pembuatan PO-nya sendiri gagal (keadaan berubah di antaranya)."""
    from routers import purchase_orders as rpo
    asli = rpo._create_po_core

    async def core(*a, periksa_saja=False, **k):
        if periksa_saja:
            return await asli(*a, periksa_saja=True, **k)
        raise galat
    monkeypatch.setattr(rpo, "_create_po_core", core)
    return lambda: monkeypatch.setattr(rpo, "_create_po_core", asli)


async def _basi(db, mko_id):
    lalu = (datetime.now(timezone.utc) - timedelta(minutes=11)).isoformat()
    await db.makloon_orders.update_one({"id": mko_id}, {"$set": {"saga_lock.started_at": lalu}})


# ═══ 1. Ditolak di muka ═════════════════════════════════════════════════════════════════════════════════════════════
@pytest.mark.parametrize("kasus,kata", [("tanpa_pemasok", "Pemasok bahan belum dipilih"), ("pemasok_nonaktif", "dinonaktifkan"),
                                        ("harga_nol", "Harga beli"), ("tanpa_gudang", "wajib dipilih"), ("barang_dihentikan", "PO bahannya tidak bisa dibuat")])
async def test_isian_po_yang_pasti_gagal_ditolak_sebelum_order_tersimpan(klien, kepala_admin, db, d, kasus, kata):
    isi = await _beli(db, d)
    if kasus == "tanpa_pemasok":
        isi.update(supplier_id="", supplier_name="")
    elif kasus == "pemasok_nonaktif":
        await db.suppliers.update_one({"id": d["sup"]}, {"$set": {"status": "inactive"}})
    elif kasus == "harga_nol":
        isi["material_price"] = 0
    elif kasus == "tanpa_gudang":
        isi["from_warehouse_id"] = ""
    else:
        await db.products.update_one({"id": d["m"]}, {"$set": {"lifecycle": "dihentikan"}})
    r = await _buat(klien, kepala_admin, isi)
    assert 400 <= r.status_code < 500 and kata in r.json()["detail"], r.text
    assert await db.makloon_orders.count_documents({"material_product_id": d["m"]}) == 0 and await _po(db, d) == []
    s = (await klien.post("/api/makloon-orders/chain-check", headers=kepala_admin, json=isi)).json()["syarat"]    # ringkasan Wizard menyebutnya lebih dulu
    assert any(x["kunci"] == "po_bahan" and kata in x["pesan"] for x in s), s


async def test_harga_nol_memakai_harga_terakhir_pemasoknya_dan_menyebutnya(klien, kepala_admin, db, d):
    await db.products.update_one({"id": d["m"]}, {"$set": {"price": 99000}})      # harga jual tidak pernah menjadi harga beli
    r = await _buat(klien, kepala_admin, await _beli(db, d, material_price=0))
    assert r.status_code == 400 and "Pemasok Bahan" in r.json()["detail"], r.text
    await _harga_terakhir(db, d, 19500)
    r = await _buat(klien, kepala_admin, await _beli(db, d, material_price=0))
    assert r.status_code == 200, r.text
    (po,) = await _po(db, d)
    assert po["items"][0]["price"] == 19500 and any("harga terakhir" in w for w in r.json()["warnings"])


async def test_pesanan_khusus_berrute_beli_bahan_ditolak_sebelum_pr_nya_lahir(klien, kepala_admin, db, d, monkeypatch):
    """Rute "beli bahan lalu celup" tidak membawa harga: dulu PO-nya jatuh ke harga jual atau gagal diam-diam."""
    tanpa_rujukan_roll(monkeypatch)
    w = await warna(db, d, tarif=9000)
    rute = await db.product_routes.find_one({"product_id": w["v"]}, {"_id": 0}) or await db.product_routes.find_one({"template_id": d["tpl"]}, {"_id": 0})
    beli = {"seq": 1, "kind": "purchase", "partner_id": d["sup"], "partner_name": "Pemasok Bahan", "output_product_id": d["m"]}
    await db.product_routes.update_one({"id": rute["id"]}, {"$set": {"steps": [beli, *({**s, "seq": i} for i, s in enumerate(rute["steps"], start=2))]}})
    od = await pesanan(db, d, w)
    r = await realisasi(klien, kepala_admin, od, d)
    assert 400 <= r.status_code < 500 and "Harga beli" in r.json()["detail"], r.text
    assert await db.purchase_requisitions.count_documents({"special_order_id": od["id"]}) == 0 and await spk_pesanan(db, od) == []
    await _harga_terakhir(db, d, 19500)
    r = await realisasi(klien, kepala_admin, od, d)
    assert r.status_code == 200, r.text
    (mko,), (po,) = await spk_pesanan(db, od), await _po(db, d)
    assert mko["po_id"] == po["id"] and po["items"][0]["price"] == 19500


# ═══ 2. Berhasil, dan gagal sesudah tersimpan ═══════════════════════════════════════════════════════════════════════
async def test_po_bahan_tertaut_dan_tidak_bertanda(klien, kepala_admin, db, d):
    r = await _buat(klien, kepala_admin, await _beli(db, d))
    assert r.status_code == 200, r.text
    mko, (po,) = r.json(), await _po(db, d)
    assert (mko["po_id"], mko["po_number"], mko["po_bahan_belum"], po["makloon_order_id"]) == (po["id"], po["po_number"], None, mko["id"])
    b = po["items"][0]
    assert "saga_lock" not in await _lihat(db, mko) and (b["quantity"], b["price"]) == (100, 21000)
    assert (b["expected_grade"], b["expected_grade_source"]) == ("A", "default")                                  # data barangnya belum bergrade: dulu PO-nya gagal diam-diam
    assert (await _lagi(klien, kepala_admin, mko["id"])).status_code == 200 and len(await _po(db, d)) == 1     # klik yang terlambat tidak membuat apa pun


async def _tanda(klien, h, mko_id):
    """Tanda "PO bahan belum dibuat" di daftar, rincian, dan meja."""
    daftar = (await klien.get("/api/makloon-orders", headers=h)).json()
    rinci = (await klien.get(f"/api/makloon-orders/{mko_id}", headers=h)).json()
    meja = (await klien.get("/api/md/desk", headers=h)).json()["queues"]
    antre = [r for q in meja if q["id"] == "makloon_tanpa_po" for r in q["rows"] if r["ref_id"] == mko_id]
    return next(x for x in daftar if x["id"] == mko_id)["po_bahan_belum"], rinci, antre


async def test_gagal_sesudah_tersimpan_bertanda_lalu_dibuat_lagi(klien, kepala_admin, db, d, monkeypatch):
    from fastapi import HTTPException
    pulih = _gagalkan(monkeypatch, HTTPException(400, "Anggaran terlampaui: Persediaan"))
    r = await _buat(klien, kepala_admin, await _beli(db, d))
    assert r.status_code == 200, r.text
    mko = r.json()
    assert "Anggaran terlampaui" in mko["po_bahan_belum"]["sebab"] and await _po(db, d) == []
    daftar, rinci, antre = await _tanda(klien, kepala_admin, mko["id"])
    assert "Anggaran terlampaui" in daftar["sebab"] and "Anggaran terlampaui" in rinci["po_bahan_belum"]["sebab"] and len(antre) == 1
    isian = rinci["po_bahan_belum"]["isian"]
    assert (isian["supplier_id"], isian["material_price"]) == (d["sup"], 21000)               # tidak perlu diketik ulang
    assert any("PO bahan belum dibuat" in t["note"] for t in rinci["timeline"])
    r = await _lagi(klien, kepala_admin, mko["id"])                                                              # masih gagal → tetap bertanda
    assert r.status_code == 200 and "Anggaran" in r.json()["po_bahan_belum"]["sebab"], r.text
    pulih()
    r = await _lagi(klien, kepala_admin, mko["id"], material_price=0)                                           # 0 = dicarikan, bukan diam-diam memakai harga semula
    assert r.status_code == 400 and "Harga beli" in r.json()["detail"], r.text
    r = await _lagi(klien, kepala_admin, mko["id"], material_price=20500)
    assert r.status_code == 200 and r.json()["po_id"] and r.json()["po_bahan_belum"] is None, r.text
    (po,) = await _po(db, d)
    assert po["items"][0]["price"] == 20500 and po["supplier_id"] == d["sup"]
    daftar, rinci, antre = await _tanda(klien, kepala_admin, mko["id"])
    assert (daftar, rinci["po_bahan_belum"], antre) == (None, None, [])


async def test_gangguan_server_tidak_membocorkan_rinciannya(klien, kepala_admin, db, d, monkeypatch):
    _gagalkan(monkeypatch, RuntimeError("mongodb://rahasia:27017"))
    r = await _buat(klien, kepala_admin, await _beli(db, d))
    assert r.status_code == 200 and "rahasia" not in r.text and "Coba lagi" in r.json()["po_bahan_belum"]["sebab"], r.text


async def test_order_lama_yang_gagal_diam_diam_ikut_terlihat(klien, kepala_admin, db, d):
    mko = (await _buat(klien, kepala_admin, await _beli(db, d))).json()
    await db.purchase_orders.delete_many({"items.product_id": d["m"]})
    await db.makloon_orders.update_one({"id": mko["id"]}, {"$set": {"po_id": "", "po_number": ""}, "$unset": {"po_bahan": ""}})
    daftar, rinci, antre = await _tanda(klien, kepala_admin, mko["id"])
    assert daftar and "Pesanan Pembelian" in rinci["po_bahan_belum"]["sebab"] and len(antre) == 1
    r = await _lagi(klien, kepala_admin, mko["id"])
    assert r.status_code == 400 and "Pemasok bahan belum dipilih" in r.json()["detail"], r.text                 # isiannya memang tidak pernah tersimpan
    assert (await _lagi(klien, kepala_admin, mko["id"], supplier_id=d["sup"], material_price=21000)).json()["po_id"]


async def test_bukan_beli_batal_atau_sudah_dikirim_tidak_bertanda(klien, kepala_admin, db, d):
    from services.makloon_po_bahan import keadaan
    dasar = {"mode": "buy_process", "po_id": "", "status": "draft", "steps": [{"status": "pending"}]}
    assert keadaan(dasar)
    for ubah in ({"mode": "process_only"}, {"po_id": "po_1"}, {"status": "cancelled"}, {"status": "completed"}, {"approval_status": "pending"}, {"steps": [{"status": "issued"}]}):
        assert keadaan({**dasar, **ubah}) is None, ubah
    mko = (await _buat(klien, kepala_admin, await _beli(db, d))).json()
    await db.makloon_orders.update_one({"id": mko["id"]}, {"$set": {"po_id": "", "status": "cancelled"}})
    assert (await _lagi(klien, kepala_admin, mko["id"])).status_code == 409


# ═══ 3. Persetujuan ═════════════════════════════════════════════════════════════════════════════════════════════════
async def test_gagal_saat_disetujui_juga_bertanda_dan_harga_baru_tidak_melewati_persetujuan(klien, kepala_admin, db, d, orang, monkeypatch):  # noqa: F811
    from fastapi import HTTPException
    await _aturan("purchase_requisition", (50 * JT, [orang["satu"]]))
    pulih = _gagalkan(monkeypatch, HTTPException(400, "Anggaran terlampaui: Persediaan"))
    mko = (await _buat(klien, kepala_admin, await _beli(db, d, 3000))).json()
    assert mko["approval_status"] == "pending" and mko["po_bahan_belum"] is None                                # belum waktunya: menunggu persetujuan
    assert (await _putus(klien, orang["h_a"], mko)).status_code == 200
    _, rinci, antre = await _tanda(klien, kepala_admin, mko["id"])
    assert rinci["approval_status"] == "approved" and "Anggaran" in rinci["po_bahan_belum"]["sebab"] and antre
    pulih()
    r = await _lagi(klien, kepala_admin, mko["id"], material_price=60000)
    assert r.status_code == 409 and "melewati" in r.json()["detail"] and await _po(db, d) == [], r.text
    assert (await _lagi(klien, kepala_admin, mko["id"])).json()["po_id"] and len(await _po(db, d)) == 1


async def test_tanpa_izin_membuat_order_tidak_bisa(klien, kepala_admin, db, d, akun, sesi):
    mko = (await _buat(klien, kepala_admin, await _beli(db, d))).json()
    await db.makloon_orders.update_one({"id": mko["id"]}, {"$set": {"po_id": ""}})
    assert (await _lagi(klien, await sesi(await akun("sales")), mko["id"])).status_code == 403


# ═══ 4. Server mati di antara order dan PO-nya ══════════════════════════════════════════════════════════════════════
@pytest.mark.parametrize("titik", ["sebelum_po", "sesudah_po"])
async def test_server_mati_di_antaranya_diteruskan_tanpa_po_ganda(klien, kepala_admin, db, d, monkeypatch, titik):
    from services import makloon_po_bahan as mpb
    from services import niat, pegangan
    asli = mpb.buat

    async def mati(*a, **k):
        if titik == "sesudah_po":
            await asli(*a, **k)
        raise Mati()
    isi = await _beli(db, d)
    with monkeypatch.context() as m, pytest.raises(BaseException), pegangan.lingkup():
        m.setattr(mpb, "buat", mati)
        await _buat(klien, kepala_admin, isi)
    order = await db.makloon_orders.find_one({"material_product_id": d["m"]}, {"_id": 0})
    assert order and not order["po_id"] and order["saga_lock"]["action"] == "mko_po_bahan"                      # ordernya selamat, dan tahu apa yang belum
    assert mpb.keadaan(order)["sedang"] is True
    r = await _lagi(klien, kepala_admin, order["id"])
    assert r.status_code == 409 and len(await _po(db, d)) == (titik == "sesudah_po"), r.text                     # masih dianggap berjalan
    await _basi(db, order["id"])
    assert "terhenti" in mpb.keadaan(await _lihat(db, order))["sebab"]
    await niat.sapu()
    kini, (po,) = await _lihat(db, order), await _po(db, d)
    assert (kini["po_id"], kini["po_number"], po["makloon_order_id"]) == (po["id"], po["po_number"], order["id"]) and "saga_lock" not in kini


async def test_tombol_meneruskan_yang_terhenti_tanpa_menunggu_penyapu(klien, kepala_admin, db, d, monkeypatch):
    from services import makloon_po_bahan as mpb
    from services import pegangan

    async def mati(*_a, **_k):
        raise Mati()
    with monkeypatch.context() as m, pytest.raises(BaseException), pegangan.lingkup():
        m.setattr(mpb, "buat", mati)
        await _buat(klien, kepala_admin, await _beli(db, d))
    order = await db.makloon_orders.find_one({"material_product_id": d["m"]}, {"_id": 0})
    await _basi(db, order["id"])
    r = await _lagi(klien, kepala_admin, order["id"])
    assert r.status_code == 200 and r.json()["po_id"] and len(await _po(db, d)) == 1, r.text


async def test_server_mati_sebelum_order_tersimpan_tidak_meninggalkan_po(klien, kepala_admin, db, d, monkeypatch):
    from services import pegangan
    from services import special_order_brief as sob

    async def mati(*_a, **_k):   # langkah terakhir sebelum ordernya ditulis; dulu PO-nya sudah lahir di titik ini
        raise Mati()
    isi = await _beli(db, d)
    with monkeypatch.context() as m, pytest.raises(BaseException), pegangan.lingkup():
        m.setattr(sob, "isi_dari_pr", mati)
        await _buat(klien, kepala_admin, isi)
    assert await _po(db, d) == [] and await db.makloon_orders.count_documents({"material_product_id": d["m"]}) == 0
